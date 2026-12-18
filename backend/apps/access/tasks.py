from django.conf import settings
from django_tasks import task

from apps.core.mail import send_or_retry
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .invitations import make_invitation_token
from .models import Membership


@task()
def send_invitation_email(restaurant_id, membership_id, attempt=0):
    with tenant_context(restaurant_id):
        member = (
            Membership.objects.select_related("restaurant")
            .filter(id=membership_id, status=Membership.Status.INVITED)
            .first()
        )
    # Things may have changed since the job was queued.
    if member is None or member.restaurant.status != Restaurant.Status.ACTIVE:
        return
    link = f"{settings.FRONTEND_URL}/join#token={make_invitation_token(member)}"
    send_or_retry(
        send_invitation_email,
        attempt=attempt,
        to=member.invited_email,
        subject="You are invited to join a restaurant's team",
        body=(
            f"{member.restaurant.name} has invited you to join their team.\n\n"
            "1. Sign in, or create an account with this email address.\n"
            f"2. Open this link within 7 days:\n{link}\n\n"
            "If you do not know this restaurant, ignore this email. You will not be added."
        ),
        restaurant_id=restaurant_id,
        membership_id=membership_id,
    )
