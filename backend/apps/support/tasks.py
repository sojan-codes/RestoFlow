from django.conf import settings
from django_tasks import task

from apps.access.models import Membership
from apps.core.mail import send_or_retry
from apps.tenancy.context import tenant_context

from .models import AccessGrant


@task()
def send_access_issued_email(restaurant_id, grant_id, owner_id, attempt=0):
    with tenant_context(restaurant_id):
        grant = AccessGrant.objects.select_related("restaurant").filter(id=grant_id).first()
        owner = (
            Membership.objects.select_related("user")
            .filter(id=owner_id, is_owner=True, status=Membership.Status.ACTIVE)
            .first()
        )
    if grant is None or owner is None:
        return
    send_or_retry(
        send_access_issued_email,
        attempt=attempt,
        to=owner.user.email,
        subject=f"Platform support can see {grant.restaurant.name}",
        body=(
            f"The platform gave one of its support staff access to {grant.restaurant.name} "
            f"without asking you first.\n\n"
            f"What they can see: {', '.join(grant.areas)}\n"
            f"For how long: {grant.hours} hours\n"
            f"Reason: {grant.reason}\n\n"
            "They can look, but change nothing. You can end it at any time, and see in the "
            f"audit log what they opened:\n{settings.FRONTEND_URL}/manage/{restaurant_id}/support"
        ),
        restaurant_id=restaurant_id,
        grant_id=grant_id,
        owner_id=owner_id,
    )
