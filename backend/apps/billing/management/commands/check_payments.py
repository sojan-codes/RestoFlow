import logging

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.billing.models import Payment
from apps.billing.services import LATE_FOR, verify
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Ask payment providers about every payment that is still open. Run it every five "
        "minutes. It makes up for jobs that were lost, and repeating it does no harm."
    )

    def handle(self, **options):
        checked = 0
        for restaurant_id in Restaurant.objects.values_list("id", flat=True):
            with tenant_context(restaurant_id):
                waiting = list(
                    Payment.objects.filter(
                        status__in=[Payment.Status.PENDING, Payment.Status.EXPIRED],
                        expires_at__gt=timezone.now() - LATE_FOR,
                    ).values_list("id", flat=True)
                )
                # Never got as far as the provider, so no money can have moved.
                Payment.objects.filter(
                    status=Payment.Status.CREATED, expires_at__lte=timezone.now()
                ).update(status=Payment.Status.EXPIRED)
            for payment_id in waiting:
                try:
                    verify(restaurant_id, payment_id)
                    checked += 1
                except Exception:  # One provider that is down must not stop the others.
                    logger.exception("Could not check payment %s", payment_id)
        self.stdout.write(f"Checked {checked} payments.")
