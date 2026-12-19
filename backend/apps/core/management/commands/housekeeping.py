from datetime import timedelta
from importlib import import_module

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.applications.models import RestaurantApplication
from apps.core.models import RateLimit
from apps.discovery.tasks import refresh_listing
from apps.exports.services import delete_forgotten_files
from apps.messaging.models import Conversation
from apps.notifications.models import Notification
from apps.orders.models import IdempotencyKey, TableSession
from apps.platform_admin.models import PlatformSettings
from apps.reports.platform import collect
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant
from apps.website.services import delete_unused_images


class Command(BaseCommand):
    help = "Delete what is expired or was never confirmed. Run it daily."

    def handle(self, **options):
        import_module(settings.SESSION_ENGINE).SessionStore.clear_expired()
        RateLimit.objects.filter(resets_at__lte=timezone.now()).delete()
        RestaurantApplication.objects.filter(
            status="unconfirmed", created_at__lte=timezone.now() - timedelta(days=7)
        ).delete()
        delete_forgotten_files()
        # There is no way to see every restaurant's data at once, so one after the other.
        yesterday = timezone.now() - timedelta(days=1)
        for restaurant_id in Restaurant.objects.values_list("id", flat=True):
            with tenant_context(restaurant_id):
                IdempotencyKey.objects.filter(created_at__lte=yesterday).delete()
                Notification.objects.filter(
                    created_at__lte=timezone.now() - timedelta(days=60)
                ).delete()
                # Visitors who only talked to the chatbot and went away.
                Conversation.objects.filter(
                    handler="bot", closed_at=None, last_message_at__lte=yesterday
                ).update(closed_at=timezone.now())
                delete_unused_images(before=yesterday)
                # Pickups that were begun but never ordered.
                TableSession.objects.filter(
                    kind="pickup", closed_at=None, orders=None, opened_at__lte=yesterday
                ).delete()
            refresh_listing.enqueue(restaurant_id=str(restaurant_id))
        collect()
        PlatformSettings.objects.update_or_create(
            id=1, defaults={"last_housekeeping_at": timezone.now()}
        )
        # Job arguments contain email addresses, so they are not kept for long.
        call_command("prune_db_task_results", min_age_days=1, failed_min_age_days=14)
