from zoneinfo import ZoneInfo

from django.conf import settings
from django_tasks import task

from apps.core.mail import send_or_retry
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .models import Complaint, Reservation

TEXT = {
    Reservation.Status.CONFIRMED: ("Your table is reserved", "We look forward to seeing you."),
    Reservation.Status.DECLINED: (
        "About your reservation",
        "Unfortunately we cannot offer you a table at that time.",
    ),
    Reservation.Status.CANCELLED: (
        "Your reservation was cancelled",
        "The restaurant had to cancel your reservation.",
    ),
}


@task()
def send_reservation_email(restaurant_id, reservation_id, attempt=0):
    with tenant_context(restaurant_id):
        found = (
            Reservation.objects.select_related("restaurant", "branch", "customer__user")
            .filter(id=reservation_id)
            .first()
        )
    # It may have changed again since this was queued.
    if (
        found is None
        or found.customer is None
        or found.status not in TEXT
        or found.restaurant.status != Restaurant.Status.ACTIVE
    ):
        return
    subject, text = TEXT[found.status]
    when = found.starts_at.astimezone(ZoneInfo(found.branch.timezone))
    answer = f"\n\nThe restaurant writes: {found.answer}" if found.answer else ""
    send_or_retry(
        send_reservation_email,
        attempt=attempt,
        to=found.customer.user.email,
        subject=f"{subject}: {found.restaurant.name}",
        body=(
            f"{text}\n\n{found.restaurant.name}, {found.branch.name}\n"
            f"{when:%A, %d %B %Y, %H:%M}\n{found.party_size} people{answer}\n\n"
            f"See your reservations:\n{settings.FRONTEND_URL}/my-orders"
        ),
        restaurant_id=restaurant_id,
        reservation_id=reservation_id,
    )


@task()
def send_complaint_email(restaurant_id, complaint_id, attempt=0):
    """The restaurant wrote an answer, or resolved it. Says what it says now."""
    with tenant_context(restaurant_id):
        found = (
            Complaint.objects.select_related("restaurant", "customer__user")
            .filter(id=complaint_id)
            .first()
        )
    if (
        found is None
        or found.customer is None
        or not found.resolution
        or found.restaurant.status != Restaurant.Status.ACTIVE
    ):
        return
    resolved = found.status == Complaint.Status.RESOLVED
    text = "has resolved your complaint" if resolved else "has answered your complaint"
    send_or_retry(
        send_complaint_email,
        attempt=attempt,
        to=found.customer.user.email,
        subject=f"About your complaint: {found.restaurant.name}",
        body=(
            f"{found.restaurant.name} {text}.\n\nThey write: {found.resolution}\n\n"
            f"You wrote: {found.body}\n\n"
            f"See all your complaints:\n{settings.FRONTEND_URL}/my-orders"
        ),
        restaurant_id=restaurant_id,
        complaint_id=complaint_id,
    )
