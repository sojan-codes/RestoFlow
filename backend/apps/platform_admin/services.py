"""Changes made by platform staff. Each is saved together with its audit record."""

from django.db import connection, transaction
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.access.models import Membership
from apps.access.tasks import send_owner_notice
from apps.audit.log import Action, record
from apps.core.errors import Conflict
from apps.core.live import access_changed
from apps.discovery.tasks import refresh_listing
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Plan, Restaurant

from .models import PlatformSettings, PlatformStaff, PlatformStaffPermission


def _permissions_of(staff):
    return sorted(staff.granted_permissions.values_list("permission", flat=True))


def _set_permissions(staff, permissions):
    staff.granted_permissions.all().delete()
    PlatformStaffPermission.objects.bulk_create(
        PlatformStaffPermission(staff=staff, permission=p) for p in sorted(set(permissions))
    )


def _locked_staff(staff_id):
    staff = PlatformStaff.objects.select_for_update().filter(id=staff_id, is_active=True).first()
    if staff is None:
        raise NotFound()
    if staff.role == PlatformStaff.Role.OWNER:
        # So the platform cannot lose its Owner, and a stolen Owner session cannot remove
        # the real one. Owners are managed only on the server.
        raise PermissionDenied("Platform Owners cannot be changed here.", code="owner_protected")
    return staff


@transaction.atomic
def appoint_staff(*, request, user, role, permissions):
    staff, created = PlatformStaff.objects.select_for_update().get_or_create(
        user=user, defaults={"role": role}
    )
    if not created:
        if staff.is_active or staff.role == PlatformStaff.Role.OWNER:
            raise Conflict("This person already works for the platform.", code="already_staff")
        staff.role, staff.is_active = role, True
        staff.save()
    _set_permissions(staff, permissions)
    record(
        Action.STAFF_APPOINTED,
        actor=request.user,
        request=request,
        target=user,
        role=role,
        permissions=_permissions_of(staff),
    )
    return staff


@transaction.atomic
def change_staff(*, request, staff_id, role, permissions):
    staff = _locked_staff(staff_id)
    role_before, permissions_before = staff.role, _permissions_of(staff)
    staff.role = role
    staff.save()
    _set_permissions(staff, permissions)
    record(
        Action.STAFF_CHANGED,
        actor=request.user,
        request=request,
        target=("user", staff.user_id),
        role_before=role_before,
        role_after=role,
        permissions_before=permissions_before,
        permissions_after=_permissions_of(staff),
    )
    return staff


@transaction.atomic
def remove_staff(*, request, staff_id):
    staff = _locked_staff(staff_id)
    permissions = _permissions_of(staff)
    staff.is_active = False
    staff.save()
    _set_permissions(staff, [])
    record(
        Action.STAFF_REMOVED,
        actor=request.user,
        request=request,
        target=("user", staff.user_id),
        role=staff.role,
        permissions=permissions,
    )


def _tell_owners(notice):
    owners = Membership.objects.filter(is_owner=True, status=Membership.Status.ACTIVE)
    for restaurant_id, member_id in owners.values_list("restaurant_id", "id"):
        send_owner_notice.enqueue(
            restaurant_id=str(restaurant_id), membership_id=str(member_id), notice=notice
        )


def set_restaurant_status(*, request, restaurant_id, status, action, **details):
    with transaction.atomic():
        # The restaurant's context is used only to change its row and to email its owners.
        # Nothing read there is shown to the person on the platform.
        with tenant_context(restaurant_id):
            restaurant = Restaurant.objects.select_for_update().filter(id=restaurant_id).first()
            if restaurant is None:
                raise NotFound()
            if restaurant.status == status:
                raise Conflict(f"This restaurant is already {status}.", code="already_done")
            restaurant.status = status
            restaurant.save(update_fields=["status", "updated_at"])
            # The owner's copy does not say who on the platform did it.
            record(
                action,
                actor=None,
                request=request,
                target=restaurant,
                restaurant_id=restaurant.id,
                **details,
            )
            access_changed(restaurant.id)
            refresh_listing.enqueue(restaurant_id=str(restaurant.id))
            _tell_owners("suspended" if status == Restaurant.Status.SUSPENDED else "reinstated")
        # Outside that context, because this is a platform event.
        record(action, actor=request.user, request=request, target=restaurant, **details)
    return restaurant


@transaction.atomic
def save_plan(*, request, serializer):
    """Add or change a plan. Only one can be the plan for new restaurants."""
    action = Action.RECORD_CHANGED if serializer.instance else Action.RECORD_ADDED
    if serializer.validated_data.get("is_default"):
        Plan.objects.filter(is_default=True).update(is_default=False)
    plan = serializer.save()
    record(action, actor=request.user, request=request, target=plan, name=plan.name)
    return plan


@transaction.atomic
def remove_plan(*, request, plan_id):
    plan = Plan.objects.select_for_update().filter(id=plan_id).first()
    if plan is None:
        raise NotFound()
    if plan.restaurants.exists():
        raise Conflict("Some restaurants are on this plan.", code="in_use")
    record(Action.RECORD_REMOVED, actor=request.user, request=request, target=plan, name=plan.name)
    plan.delete()


def choose_plan(*, request, restaurant_id, plan):
    """What was made before stays, even if the new plan allows less."""
    with transaction.atomic():
        with tenant_context(restaurant_id):
            restaurant = (
                Restaurant.objects.select_for_update(of=("self",))
                .select_related("plan")
                .filter(id=restaurant_id)
                .first()
            )
            if restaurant is None:
                raise NotFound()
            before, restaurant.plan = restaurant.plan, plan
            restaurant.save(update_fields=["plan", "updated_at"])
        record(
            Action.PLAN_CHANGED,
            actor=request.user,
            request=request,
            target=restaurant,
            before=before.name if before else "no plan",
            after=plan.name if plan else "no plan",
        )
    return restaurant


@transaction.atomic
def change_settings(*, request, **values):
    current, _ = PlatformSettings.objects.select_for_update().get_or_create(id=1)
    for name, after in values.items():
        before = getattr(current, name)
        if before != after:
            setattr(current, name, after)
            record(
                Action.SETTING_CHANGED,
                actor=request.user,
                request=request,
                setting=name,
                before=str(before),
                after=str(after),
            )
    current.save()
    return current


@transaction.atomic
def create_owner(*, user, allow_additional, operator, new_account):
    """Make someone Platform Owner. Only for the server command; no API may call this."""
    with connection.cursor() as cursor:
        # One at a time, so two commands cannot both see that there is no Owner yet.
        cursor.execute("LOCK TABLE platform_admin_platformstaff IN SHARE ROW EXCLUSIVE MODE")
    owners = PlatformStaff.objects.filter(
        role=PlatformStaff.Role.OWNER, is_active=True, user__is_active=True
    )
    if owners.exists() and not allow_additional:
        raise Conflict("There is already a Platform Owner.")
    staff, _ = PlatformStaff.objects.update_or_create(
        user=user, defaults={"role": PlatformStaff.Role.OWNER, "is_active": True}
    )
    _set_permissions(staff, [])  # An Owner has every permission without any being stored.
    record(
        Action.OWNER_CREATED,
        actor=None,
        target=user,
        operator=operator,
        new_account=new_account,
    )
    return staff
