from datetime import timedelta

from django.utils import timezone
from django_tasks import task

from .models import Payment

# For customers who paid and closed the page. A job that is lost, for example in a power cut,
# is made up for by "manage.py check_payments", which runs every few minutes.
RECHECK_AFTER = [timedelta(minutes=m) for m in (1, 3, 5, 10, 30, 120)]


@task()
def check_payment(restaurant_id, payment_id, attempt=0):
    from . import services

    status = services.verify(restaurant_id, payment_id)
    done = status not in (Payment.Status.PENDING, Payment.Status.EXPIRED)
    if not done and attempt + 1 < len(RECHECK_AFTER):
        check_payment.using(run_after=timezone.now() + RECHECK_AFTER[attempt + 1]).enqueue(
            restaurant_id=restaurant_id, payment_id=payment_id, attempt=attempt + 1
        )
