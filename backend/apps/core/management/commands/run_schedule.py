import logging
import time
from datetime import timedelta

from django.core.management import CommandError, call_command
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

logger = logging.getLogger(__name__)

DAILY_AT = 21  # UTC, which is 02:45 in Nepal.
EVERY = {"check_payments": timedelta(minutes=5), "check_system": timedelta(minutes=15)}
REMIND = timedelta(hours=12)


class Schedule:
    """Decides what is due. Separate from the loop, so that it can be tested."""

    def __init__(self, now):
        self.last = dict.fromkeys(EVERY, now)
        # After a restart the cleanup runs once. Doing it twice a day does no harm.
        self.cleaned = None
        self.mailed, self.problem = None, ""

    def due(self, now):
        if self.cleaned is None or (now.hour >= DAILY_AT and self.cleaned != now.date()):
            self.cleaned = now.date() if now.hour >= DAILY_AT else now.date() - timedelta(days=1)
            yield "housekeeping"
        for name, every in EVERY.items():
            if now - self.last[name] >= every:
                self.last[name] = now
                yield name

    def should_mail(self, problem, now):
        """Once for each new problem, and then now and again for as long as it lasts."""
        if problem == self.problem and self.mailed and now - self.mailed < REMIND:
            return False
        self.problem, self.mailed = problem, now
        return True


class Command(BaseCommand):
    help = "Run the daily cleanup, the payment check and the system check at their times."

    def handle(self, **options):
        schedule = Schedule(timezone.now())
        while True:
            now = timezone.now()
            for name in schedule.due(now):
                self.run(name, schedule, now)
            time.sleep(20)

    def run(self, name, schedule, now):
        close_old_connections()  # The database may have been restarted meanwhile.
        try:
            call_command(name)
            if name == "check_system":
                schedule.problem = ""
        except CommandError as error:
            logger.error("%s: %s", name, error)
            if name == "check_system" and schedule.should_mail(str(error), now):
                try:
                    call_command(name, "--mail")
                except CommandError:
                    pass  # The same problem again, now sent.
        except Exception:
            logger.exception("%s failed", name)  # The next one must still get its turn.
        finally:
            close_old_connections()
