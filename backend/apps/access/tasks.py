"""Emails about a restaurant's team and owners.

Each job gets IDs only, opens the tenant context itself, and checks that its email still
makes sense, because things may have changed since it was queued.
"""

from django.conf import settings
from django.utils import timezone
from django_tasks import task

from apps.accounts.models import User
from apps.core.mail import send_or_retry
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .models import Membership, OwnershipChange


def _link(page, token):
    return f"{settings.FRONTEND_URL}/{page}#token={token}"


@task()
def send_invitation_email(restaurant_id, membership_id, attempt=0):
    from .invitations import make_invitation_token

    with tenant_context(restaurant_id):
        member = (
            Membership.objects.select_related("restaurant")
            .filter(id=membership_id, status=Membership.Status.INVITED)
            .first()
        )
    if member is None or member.restaurant.status != Restaurant.Status.ACTIVE:
        return
    send_or_retry(
        send_invitation_email,
        attempt=attempt,
        to=member.invited_email,
        subject="You are invited to join a restaurant's team",
        body=(
            f"{member.restaurant.name} has invited you to join their team.\n\n"
            "1. Sign in, or create an account with this email address.\n"
            f"2. Open this link within 7 days:\n{_link('join', make_invitation_token(member))}\n\n"
            "If you do not know this restaurant, ignore this email. You will not be added."
        ),
        restaurant_id=restaurant_id,
        membership_id=membership_id,
    )


def _load_change(restaurant_id, change_id, status):
    with tenant_context(restaurant_id):
        change = (
            OwnershipChange.objects.select_related("restaurant", "requested_by__user")
            .filter(id=change_id, status=status, expires_at__gt=timezone.now())
            .first()
        )
    if change and change.restaurant.status == Restaurant.Status.ACTIVE:
        return change
    return None


_WHAT = {
    "add": "add another owner",
    "transfer": "transfer your ownership to someone else. You will no longer be an owner",
    "remove": "remove an owner",
}


@task()
def send_ownership_confirmation(restaurant_id, change_id, attempt=0):
    from .ownership import make_confirmation_token

    change = _load_change(restaurant_id, change_id, OwnershipChange.Status.UNCONFIRMED)
    if change is None:
        return
    link = _link("ownership/confirm", make_confirmation_token(change))
    send_or_retry(
        send_ownership_confirmation,
        attempt=attempt,
        to=change.requested_by.user.email,
        subject="Confirm a change of ownership",
        body=(
            f"You asked to {_WHAT[change.kind]}.\nRestaurant: {change.restaurant.name}\n\n"
            f"To go ahead, open this link within 24 hours, while signed in:\n{link}\n\n"
            "If this was not you, someone has your password. Do not open the link. Reset your "
            f"password now:\n{settings.FRONTEND_URL}/forgot-password"
        ),
        restaurant_id=restaurant_id,
        change_id=change_id,
    )


@task()
def send_ownership_invitation(restaurant_id, change_id, attempt=0):
    from .ownership import make_acceptance_token

    change = _load_change(restaurant_id, change_id, OwnershipChange.Status.WAITING)
    if change is None:
        return
    if change.kind == OwnershipChange.Kind.FIRST:
        intro = f"Your application was approved. {change.restaurant.name} is ready for you."
    else:
        intro = f"You are invited to become an owner of {change.restaurant.name}."
    start = ""
    if change.not_before:
        start = f"The link starts working on {change.not_before:%Y-%m-%d %H:%M} UTC.\n"
    send_or_retry(
        send_ownership_invitation,
        attempt=attempt,
        to=change.email,
        subject="Become the owner of a restaurant",
        body=(
            f"{intro} An owner has complete control of the restaurant.\n\n"
            "1. Sign in, or create an account with this email address.\n"
            f"2. Open this link before {change.expires_at:%Y-%m-%d}:\n"
            f"{_link('ownership/accept', make_acceptance_token(change))}\n{start}\n"
            "If you do not know this restaurant, ignore this email."
        ),
        restaurant_id=restaurant_id,
        change_id=change_id,
    )


_ACT = "If you did not expect this, sign in and cancel it under Owners, then reset your password."
NOTICES = {  # name: (subject, text)
    "owner_invited": (
        "Someone was invited as an owner",
        f"An owner invited someone to become an owner too. {_ACT}",
    ),
    "transfer_started": (
        "A transfer of ownership was started",
        f"An owner is transferring their ownership to someone else. {_ACT}",
    ),
    "owner_added": (
        "There is a new owner",
        "Someone accepted an invitation and is now an owner.",
    ),
    "owner_removed": (
        "An owner was removed",
        "An owner was removed from this restaurant.",
    ),
    "ownership_transferred": (
        "Ownership has changed",
        "This restaurant has a new owner. At least one earlier owner no longer has access.",
    ),
    "change_cancelled": (
        "A change of ownership was cancelled",
        "A planned change of ownership was cancelled. Nothing has changed.",
    ),
    "recovery_started": (
        "Someone has asked to recover this restaurant",
        "The platform was asked to give ownership to another person, because an owner reported "
        "that they lost access. Nothing happens for 7 days.\n\nIf you still have access, sign in "
        "and cancel it under Owners. If you are the person who asked, you need to do nothing.",
    ),
    "suspended": (
        "Your restaurant was suspended",
        "The platform has suspended this restaurant. Its records are kept, and you can still "
        "export your data. Contact the platform for details.",
    ),
    "reinstated": (
        "Your restaurant is active again",
        "The platform has reinstated this restaurant.",
    ),
    "export_ready": (
        "Your data export is ready",
        "Sign in to download it within 24 hours. If you did not ask for it, reset your "
        "password now.",
    ),
}


@task()
def send_owner_notice(restaurant_id, membership_id, notice, attempt=0):
    """Also reaches someone who has just stopped being an owner."""
    subject, text = NOTICES[notice]
    with tenant_context(restaurant_id):
        member = (
            Membership.objects.select_related("restaurant", "user")
            .filter(id=membership_id, user__is_active=True)
            .first()
        )
    if member is None:
        return
    send_or_retry(
        send_owner_notice,
        attempt=attempt,
        to=member.user.email,
        subject=subject,
        body=f"Restaurant: {member.restaurant.name}\n\n{text}\n\n{settings.FRONTEND_URL}",
        restaurant_id=restaurant_id,
        membership_id=membership_id,
        notice=notice,
    )


@task()
def send_recovery_notice_to_platform(user_id, restaurant_id, attempt=0):
    user = User.objects.filter(id=user_id, is_active=True).first()
    restaurant = Restaurant.objects.filter(id=restaurant_id).first()
    if user is None or restaurant is None:
        return
    send_or_retry(
        send_recovery_notice_to_platform,
        attempt=attempt,
        to=user.email,
        subject="An ownership recovery was started",
        body=(
            f"A Platform Owner started a recovery for {restaurant.name}. It takes effect in 7 days "
            "at the earliest.\n\nIf you do not know about this, cancel it and check the audit log."
        ),
        user_id=user_id,
        restaurant_id=restaurant_id,
    )
