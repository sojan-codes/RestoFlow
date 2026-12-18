"""Changes made by platform staff. Each is saved together with its audit record."""

from django.db import connection, transaction
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.audit.log import Action, record
from apps.core.errors import Conflict
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .models import PlatformStaff, PlatformStaffPermission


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


def set_restaurant_status(*, request, restaurant_id, status, action, **details):
    with transaction.atomic():
        # The restaurant's context covers only its own row here. No tenant data is read.
        with tenant_context(restaurant_id):
            restaurant = Restaurant.objects.select_for_update().filter(id=restaurant_id).first()
            if restaurant is None:
                raise NotFound()
            if restaurant.status == status:
                raise Conflict(f"This restaurant is already {status}.", code="already_done")
            restaurant.status = status
            restaurant.save(update_fields=["status", "updated_at"])
        # Outside that context, because this is a platform event.
        record(action, actor=request.user, request=request, target=restaurant, **details)
    return restaurant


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
