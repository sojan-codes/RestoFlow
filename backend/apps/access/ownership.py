"""Who owns a restaurant, and every way that can change.

An owner controls everything in a restaurant, so no single step is ever enough:

- Adding, transferring and removing need the owner's password, and then a link sent to that
  same owner's email. A stolen session, even with the password, cannot do it alone.
- A new owner must accept, from a verified account with the invited address.
- All owners are told by email at each stage, and any of them can cancel.
- Recovery is for owners who lost their account. Only a Platform Owner can start it, it
  waits a week while the current owners are told, and it can never benefit platform staff.

docs/OWNERSHIP.md describes the rules for people.
"""

from datetime import timedelta

from django.core import signing
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, PermissionDenied

from apps.accounts.models import User
from apps.audit.log import Action, record
from apps.core.errors import Conflict
from apps.core.live import access_changed
from apps.platform_admin.models import PlatformStaff
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .management import BeyondAuthority, Change
from .models import Membership, OwnershipChange
from .tasks import (
    send_owner_notice,
    send_ownership_confirmation,
    send_ownership_invitation,
    send_recovery_notice_to_platform,
)

Kind = OwnershipChange.Kind
Status = OwnershipChange.Status

CONFIRM_WITHIN = timedelta(days=1)
ACCEPT_WITHIN = timedelta(days=7)
FIRST_OWNER_WITHIN = timedelta(days=14)
RECOVERY_WAIT = timedelta(days=7)
RECOVERY_ACCEPT_WITHIN = timedelta(days=14)

_CONFIRM, _ACCEPT = "ownership.confirm", "ownership.accept"


class InvalidOwnershipLink(APIException):
    status_code = 400
    default_code = "invalid_link"
    default_detail = "This link is not valid any more."


# --- tokens --------------------------------------------------------------------------------
# Each stage has its own salt, so a link for one stage is useless for the other. What a link
# still allows is decided by the stored change, not by the link.


def make_confirmation_token(change):
    return signing.dumps([str(change.restaurant_id), str(change.id)], salt=_CONFIRM)


def make_acceptance_token(change):
    return signing.dumps([str(change.restaurant_id), str(change.id), change.email], salt=_ACCEPT)


def _read(token, salt):
    try:
        return signing.loads(token, salt=salt, max_age=timedelta(days=30))
    except signing.BadSignature as error:
        raise InvalidOwnershipLink() from error


# --- helpers, all used inside a tenant context and after locking the restaurant ------------


def _lock_restaurant(restaurant_id):
    return Restaurant.objects.select_for_update(no_key=True).filter(id=restaurant_id).first()


def active_owners():
    """Owners who can really sign in. The last of these may never be removed."""
    return Membership.objects.filter(
        is_owner=True, status=Membership.Status.ACTIVE, user__is_active=True
    )


def open_changes():
    return OwnershipChange.objects.filter(
        status__in=[Status.UNCONFIRMED, Status.WAITING], expires_at__gt=timezone.now()
    )


def _close(changes):
    """End changes without effect. The email address is not needed any more."""
    changes.filter(status__in=[Status.UNCONFIRMED, Status.WAITING]).update(
        status=Status.CANCELLED, email="", updated_at=timezone.now()
    )


def _close_expired():
    # Not the first owner's invitation: a reviewer can send that one again after it expired.
    _close(OwnershipChange.objects.filter(expires_at__lte=timezone.now()).exclude(kind=Kind.FIRST))


def _tell_owners(notice, *, also=()):
    """Queue one email for each owner, and for anyone in `also` who just stopped being one."""
    ids = set(active_owners().values_list("id", flat=True)) | {member.id for member in also}
    for member in Membership.objects.filter(id__in=ids):
        send_owner_notice.enqueue(
            restaurant_id=str(member.restaurant_id), membership_id=str(member.id), notice=notice
        )


def _refuse_existing_owner(email):
    if Membership.objects.filter(
        is_owner=True, status=Membership.Status.ACTIVE, user__email=email
    ).exists():
        raise Conflict("This person is already an owner.", code="already_owner")
    if open_changes().filter(email=email).exists():
        raise Conflict("This person has already been asked.", code="already_requested")


def _make_owner(restaurant, user):
    member = Membership.objects.filter(user=user).exclude(status=Membership.Status.REMOVED).first()
    # An invitation to the team makes no sense any more.
    Membership.objects.filter(invited_email=user.email, status=Membership.Status.INVITED).delete()
    if member is None:
        return Membership.objects.create(restaurant=restaurant, user=user, is_owner=True)
    # An owner can do everything, so earlier roles and exceptions no longer mean anything.
    member.branch_assignments.all().delete()
    member.overrides.all().delete()
    member.is_owner, member.suspended_by_owner = True, False
    member.status = Membership.Status.ACTIVE
    member.save()
    return member


def _end_ownership(member):
    member.is_owner, member.status = False, Membership.Status.REMOVED
    member.save()
    access_changed(member.restaurant_id)
    # Nothing they started may still take effect.
    _close(OwnershipChange.objects.filter(requested_by=member))


def _is_platform_staff(user):
    return PlatformStaff.objects.filter(user=user, is_active=True).exists()


# --- started by an owner -------------------------------------------------------------------


def _owner_change(request):
    change = Change(request)  # Locks, and looks up the person's access again.
    if not change.actor.is_owner:
        raise BeyondAuthority()
    _close_expired()
    return change


def _ask_for_confirmation(change, **fields):
    row = OwnershipChange.objects.create(
        restaurant=change.actor.restaurant,
        requested_by=change.actor.membership,
        status=Status.UNCONFIRMED,
        expires_at=timezone.now() + CONFIRM_WITHIN,
        **fields,
    )
    change.record(Action.OWNERSHIP_REQUESTED, row, kind=row.kind)
    send_ownership_confirmation.enqueue(restaurant_id=str(row.restaurant_id), change_id=str(row.id))
    return row


def request_new_owner(*, request, email, transfer):
    change = _owner_change(request)
    _refuse_existing_owner(email)
    return _ask_for_confirmation(change, kind=Kind.TRANSFER if transfer else Kind.ADD, email=email)


def request_removal(*, request, member_id):
    change = _owner_change(request)
    target = Membership.objects.filter(
        id=member_id, is_owner=True, status=Membership.Status.ACTIVE
    ).first()
    if target is None:
        raise NotFound()
    _refuse_last_owner(target)
    if open_changes().filter(target=target).exists():
        raise Conflict("This has already been asked for.", code="already_requested")
    return _ask_for_confirmation(change, kind=Kind.REMOVE, target=target)


def _refuse_last_owner(target):
    if not active_owners().exclude(id=target.id).exists():
        raise Conflict("A restaurant must keep at least one owner.", code="last_owner")


def cancel_change(*, request, change_id):
    """Any owner can stop any change, including a recovery started by the platform."""
    change = _owner_change(request)
    row = open_changes().filter(id=change_id).first()
    if row is None:
        raise NotFound()
    _close(OwnershipChange.objects.filter(id=row.id))
    change.record(Action.OWNERSHIP_CANCELLED, row, kind=row.kind)
    _tell_owners("change_cancelled")


# --- the two links -------------------------------------------------------------------------


def _record_both(action, *, request, restaurant, target, **details):
    """Ownership concerns both the restaurant and the platform, so both logs get it.

    Returns a function for the platform's record, which must wait until the restaurant's
    context has been closed.
    """
    record(
        action,
        actor=request.user,
        request=request,
        target=target,
        restaurant_id=restaurant.id,
        **details,
    )
    return lambda: record(action, actor=request.user, request=request, target=restaurant, **details)


@transaction.atomic
def confirm_change(*, request, token):
    """The owner who asked has opened the link from their own mailbox."""
    restaurant_id, change_id = _read(token, _CONFIRM)
    record_for_platform = None
    with tenant_context(restaurant_id):
        restaurant = _lock_restaurant(restaurant_id)
        row = (
            open_changes()
            .select_related("requested_by", "target")
            .filter(id=change_id, status=Status.UNCONFIRMED)
            .first()
        )
        if (
            row is None
            or restaurant.status != Restaurant.Status.ACTIVE
            or not active_owners().filter(id=row.requested_by_id).exists()
        ):
            raise InvalidOwnershipLink()
        if row.requested_by.user_id != request.user.pk:
            raise PermissionDenied("Sign in with the account that asked.", code="wrong_account")

        if row.kind == Kind.REMOVE:
            record_for_platform = _remove_owner(request, restaurant, row)
        else:
            row.status, row.expires_at = Status.WAITING, timezone.now() + ACCEPT_WITHIN
            row.save()
            record(
                Action.OWNERSHIP_CONFIRMED,
                actor=request.user,
                request=request,
                target=row,
                restaurant_id=restaurant.id,
                kind=row.kind,
            )
            send_ownership_invitation.enqueue(
                restaurant_id=str(restaurant.id), change_id=str(row.id)
            )
            _tell_owners("transfer_started" if row.kind == Kind.TRANSFER else "owner_invited")
    if record_for_platform:
        record_for_platform()
    return row


def _remove_owner(request, restaurant, row):
    if not active_owners().filter(id=row.target_id).exists():
        raise InvalidOwnershipLink()
    _refuse_last_owner(row.target)
    _end_ownership(row.target)
    row.status = Status.COMPLETED
    row.save()
    _tell_owners("owner_removed", also=[row.target])
    return _record_both(
        Action.OWNERSHIP_REMOVED, request=request, restaurant=restaurant, target=row.target
    )


@transaction.atomic
def accept_ownership(*, request, token):
    """The invited person accepts. This is the only way anyone ever becomes an owner."""
    restaurant_id, change_id, email = _read(token, _ACCEPT)
    if request.user.email != email:
        raise PermissionDenied("Sign in with the account that was invited.", code="wrong_account")
    with tenant_context(restaurant_id):
        restaurant = _lock_restaurant(restaurant_id)
        row = (
            open_changes()
            .select_related("requested_by")
            .filter(id=change_id, status=Status.WAITING, email=email)
            .first()
        )
        if row is None or restaurant.status != Restaurant.Status.ACTIVE:
            raise InvalidOwnershipLink()
        if row.not_before and row.not_before > timezone.now():
            raise Conflict(
                f"You can accept this from {row.not_before:%Y-%m-%d %H:%M} UTC.", code="too_early"
            )
        started_by_owner = row.kind in (Kind.ADD, Kind.TRANSFER)
        if started_by_owner and not active_owners().filter(id=row.requested_by_id).exists():
            raise InvalidOwnershipLink()
        if row.kind == Kind.RECOVERY and _is_platform_staff(request.user):
            raise PermissionDenied("Platform staff cannot recover a restaurant for themselves.")

        member = _make_owner(restaurant, request.user)
        former = []
        if row.kind == Kind.TRANSFER:
            former = [row.requested_by]
        elif row.kind == Kind.RECOVERY and row.replaces_owners:
            former = list(
                Membership.objects.filter(is_owner=True)
                .exclude(id=member.id)
                .exclude(status=Membership.Status.REMOVED)
            )
        row.status, row.email = Status.COMPLETED, ""
        row.save()
        for owner in former:
            _end_ownership(owner)
        if row.kind == Kind.RECOVERY:
            _close(OwnershipChange.objects.all())
        _tell_owners(
            "ownership_transferred" if former else "owner_added",
            also=former,
        )
        record_for_platform = _record_both(
            Action.OWNERSHIP_TRANSFERRED if former else Action.OWNERSHIP_ADDED,
            request=request,
            restaurant=restaurant,
            target=member,
            kind=row.kind,
            **({"previous_owners": [str(owner.user_id) for owner in former]} if former else {}),
        )
    record_for_platform()
    return restaurant


# --- started by the platform ---------------------------------------------------------------


def invite_first_owner(*, restaurant, email):
    """For a restaurant that was just approved and has no owner yet."""
    with tenant_context(restaurant.id):
        row = OwnershipChange.objects.create(
            restaurant=restaurant,
            kind=Kind.FIRST,
            status=Status.WAITING,
            email=email,
            expires_at=timezone.now() + FIRST_OWNER_WITHIN,
        )
        send_ownership_invitation.enqueue(restaurant_id=str(restaurant.id), change_id=str(row.id))


def resend_first_invitation(restaurant_id):
    with tenant_context(restaurant_id):
        _lock_restaurant(restaurant_id)
        row = OwnershipChange.objects.filter(kind=Kind.FIRST, status=Status.WAITING).first()
        if row is None:
            raise Conflict("The owner has already accepted.", code="already_accepted")
        row.expires_at = timezone.now() + FIRST_OWNER_WITHIN
        row.save()
        send_ownership_invitation.enqueue(restaurant_id=str(restaurant_id), change_id=str(row.id))


def _recovery_record(action, *, request, restaurant, target, **details):
    """The restaurant's copy does not name the person on the platform."""
    record(
        action,
        actor=None,
        request=request,
        target=target,
        restaurant_id=restaurant.id,
        **details,
    )


def start_recovery(*, request, restaurant_id, email, replaces_owners, methods, case, confirm_name):
    with transaction.atomic():
        with tenant_context(restaurant_id):
            restaurant = _lock_restaurant(restaurant_id)
            if restaurant is None:
                raise NotFound()
            if restaurant.status != Restaurant.Status.ACTIVE:
                raise Conflict("Reinstate the restaurant first.", code="restaurant_suspended")
            if confirm_name != restaurant.name:
                raise Conflict("The name does not match this restaurant.", code="wrong_name")
            _close_expired()
            if open_changes().filter(kind=Kind.RECOVERY).exists():
                raise Conflict("A recovery is already running.", code="already_requested")
            _refuse_existing_owner(email)
            user = User.objects.filter(email=email, is_active=True).first()
            if user is None:
                raise Conflict("No active account uses this email.", code="no_account")
            if _is_platform_staff(user):
                raise PermissionDenied("Platform staff cannot become owners through recovery.")
            now = timezone.now()
            row = OwnershipChange.objects.create(
                restaurant=restaurant,
                kind=Kind.RECOVERY,
                status=Status.WAITING,
                email=email,
                replaces_owners=replaces_owners,
                not_before=now + RECOVERY_WAIT,
                expires_at=now + RECOVERY_WAIT + RECOVERY_ACCEPT_WITHIN,
            )
            details = {"case": case, "methods": sorted(methods), "replaces_owners": replaces_owners}
            _recovery_record(
                Action.RECOVERY_STARTED,
                request=request,
                restaurant=restaurant,
                target=row,
                **details,
            )
            _tell_owners("recovery_started")
            send_ownership_invitation.enqueue(
                restaurant_id=str(restaurant.id), change_id=str(row.id)
            )
        record(
            Action.RECOVERY_STARTED,
            actor=request.user,
            request=request,
            target=restaurant,
            **details,
        )
        for staff in PlatformStaff.objects.filter(role=PlatformStaff.Role.OWNER, is_active=True):
            send_recovery_notice_to_platform.enqueue(
                user_id=str(staff.user_id), restaurant_id=str(restaurant.id)
            )
    return row


def recoveries(restaurant_id):
    with tenant_context(restaurant_id):
        if not Restaurant.objects.filter(id=restaurant_id).exists():
            raise NotFound()
        return list(OwnershipChange.objects.filter(kind=Kind.RECOVERY).order_by("-id"))


def cancel_recovery(*, request, restaurant_id, change_id):
    with transaction.atomic():
        with tenant_context(restaurant_id):
            restaurant = _lock_restaurant(restaurant_id)
            row = open_changes().filter(id=change_id, kind=Kind.RECOVERY).first()
            if row is None:
                raise NotFound()
            _close(OwnershipChange.objects.filter(id=row.id))
            _recovery_record(
                Action.RECOVERY_CANCELLED, request=request, restaurant=restaurant, target=row
            )
            _tell_owners("change_cancelled")
        record(Action.RECOVERY_CANCELLED, actor=request.user, request=request, target=restaurant)
