"""Support tickets, and letting platform staff look at a restaurant.

Everything here runs inside the restaurant's context.
"""

from datetime import timedelta

from django.utils import timezone

from apps.access.models import Membership
from apps.audit.log import Action, record
from apps.core.errors import Conflict
from apps.notifications.services import notify_members

from .models import AccessGrant, SupportMessage, SupportTicket

Status = SupportTicket.Status
Grant = AccessGrant.Status


def owners():
    return Membership.objects.filter(is_owner=True, status=Membership.Status.ACTIVE)


def open_ticket(restaurant_id, *, subject, body, author, member=None):
    ticket = SupportTicket.objects.create(
        restaurant_id=restaurant_id, subject=subject, opened_by=member
    )
    write(ticket, author, body, from_platform=member is None)
    return ticket


def write(ticket, author, body, *, from_platform):
    """Writing to a closed ticket opens it again."""
    SupportMessage.objects.create(
        restaurant_id=ticket.restaurant_id,
        ticket=ticket,
        author=author,
        from_platform=from_platform,
        body=body,
    )
    ticket.status = Status.ANSWERED if from_platform else Status.OPEN
    ticket.save()
    if from_platform:
        told = [ticket.opened_by] if ticket.opened_by else owners()
        notify_members(told, "support.answered", subject=ticket.subject)


def close(ticket):
    ticket.status = Status.CLOSED
    ticket.save()


# --- access --------------------------------------------------------------------------------


def _record(action, grant, request, **details):
    record(
        action,
        actor=request.user,
        request=request,
        target=grant,
        restaurant_id=grant.restaurant_id,
        areas=list(grant.areas),
        hours=str(grant.hours),
        **details,
    )


def ask(ticket, staff, request, *, areas, hours, reason):
    """Ask the owners for access."""
    waiting = ticket.grants.filter(staff=staff, status=Grant.REQUESTED)
    if waiting.exists():
        raise Conflict("You have asked already.", code="already_asked")
    grant = AccessGrant.objects.create(
        restaurant_id=ticket.restaurant_id,
        ticket=ticket,
        staff=staff,
        areas=sorted(set(areas)),
        hours=hours,
        reason=reason,
    )
    _record(Action.SUPPORT_REQUESTED, grant, request, reason=reason)
    notify_members(owners(), "support.access_requested", reason=reason)
    return grant


def _begin(grant, request, **changes):
    grant.status = Grant.ACTIVE
    grant.expires_at = timezone.now() + timedelta(hours=grant.hours)
    for name, value in changes.items():
        setattr(grant, name, value)
    grant.save()
    _record(Action.SUPPORT_GRANTED, grant, request, by_platform=grant.issued_by_platform)


def _require(grant, status):
    if grant.status != status:
        raise Conflict(f"This is already {grant.status}.", code="wrong_status")


def approve(grant, member, request):
    _require(grant, Grant.REQUESTED)
    _begin(grant, request, approved_by=member)


def refuse(grant, member, request):
    _require(grant, Grant.REQUESTED)
    grant.status = Grant.REFUSED
    grant.save()
    _record(Action.SUPPORT_REFUSED, grant, request)


def end(grant, request):
    """Either side can end it at any time."""
    if grant.status not in (Grant.REQUESTED, Grant.ACTIVE):
        raise Conflict(f"This is already {grant.status}.", code="wrong_status")
    grant.status = Grant.ENDED
    grant.save()
    _record(Action.SUPPORT_ENDED, grant, request)


def issue(ticket, staff, request, *, areas, hours, reason):
    """For the Platform Owner, when no owner can be reached. Every owner hears of it."""
    from .tasks import send_access_issued_email

    grant = AccessGrant(
        restaurant_id=ticket.restaurant_id,
        ticket=ticket,
        staff=staff,
        areas=sorted(set(areas)),
        hours=hours,
        reason=reason,
    )
    _begin(grant, request, issued_by_platform=True)
    told = list(owners())
    notify_members(told, "support.access_issued", reason=reason)
    for owner in told:
        send_access_issued_email.enqueue(
            restaurant_id=str(ticket.restaurant_id), grant_id=str(grant.id), owner_id=str(owner.id)
        )
    return grant
