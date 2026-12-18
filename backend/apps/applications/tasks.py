from django.conf import settings
from django_tasks import task

from apps.core.mail import send_or_retry

from .models import RestaurantApplication

# These emails do not repeat what was typed into the public form, because anyone can enter
# someone else's address there.


def _link(application):
    from .services import make_tracking_token

    return f"{settings.FRONTEND_URL}/application#token={make_tracking_token(application)}"


@task()
def send_application_received(application_id, attempt=0):
    application = RestaurantApplication.objects.filter(id=application_id).first()
    if application is None:
        return
    send_or_retry(
        send_application_received,
        attempt=attempt,
        to=application.email,
        subject="Confirm your restaurant application",
        body=(
            "We received an application for a restaurant with this email address.\n\n"
            "Open this link within 7 days to confirm it. Only then will we review it. You can "
            f"use the same link later to see its status:\n{_link(application)}\n\n"
            "If you did not apply, ignore this email. The application will be deleted."
        ),
        application_id=application_id,
    )


@task()
def send_rejection(application_id, attempt=0):
    application = RestaurantApplication.objects.filter(
        id=application_id, status=RestaurantApplication.Status.REJECTED
    ).first()
    if application is None:
        return
    send_or_retry(
        send_rejection,
        attempt=attempt,
        to=application.email,
        subject="About your restaurant application",
        body=(
            "We could not approve your application.\n\n"
            f"Reason: {application.reason}\n\n"
            f"You can see it here, and you are welcome to apply again:\n{_link(application)}"
        ),
        application_id=application_id,
    )
