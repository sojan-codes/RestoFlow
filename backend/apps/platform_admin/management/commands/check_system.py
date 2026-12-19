import json

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder

from apps.platform_admin.system import status


class Command(BaseCommand):
    help = (
        "Say whether everything around the app is running, and fail if not. Run it every few "
        "minutes. With --mail, problems go to ALERT_EMAIL."
    )

    def add_arguments(self, parser):
        parser.add_argument("--mail", action="store_true")

    def handle(self, **options):
        found = status()
        self.stdout.write(json.dumps(found, cls=DjangoJSONEncoder))
        if found["ok"]:
            return
        if options["mail"] and settings.ALERT_EMAIL:
            # Not through the job queue, which may be the very thing that stopped.
            send_mail(
                f"Problem at {settings.FRONTEND_URL}",
                "\n".join(found["problems"]),
                settings.DEFAULT_FROM_EMAIL,
                [settings.ALERT_EMAIL],
            )
        raise CommandError(" ".join(found["problems"]))
