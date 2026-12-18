from importlib import import_module

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.core.models import RateLimit


class Command(BaseCommand):
    help = "Delete expired sessions, old attempt counters and finished jobs. Run it daily."

    def handle(self, **options):
        import_module(settings.SESSION_ENGINE).SessionStore.clear_expired()
        RateLimit.objects.filter(resets_at__lte=timezone.now()).delete()
        # Job arguments contain email addresses, so they are not kept for long.
        call_command("prune_db_task_results", min_age_days=1, failed_min_age_days=14)
