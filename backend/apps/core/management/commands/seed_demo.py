import secrets

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.core import demo


class Command(BaseCommand):
    help = (
        "Fill a development database with a sample restaurant and sign-ins for every kind of "
        "person. Safe to repeat: it adds what is missing. Refuses to run in production."
    )

    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError("This is only for development.")
        logins = settings.BASE_DIR.parent / ".local" / "demo-logins.txt"
        password = secrets.token_urlsafe(12)
        with transaction.atomic():
            people = demo.create_people()
            for user in people.values():
                user.set_password(password)  # Ends earlier demo sessions.
                user.save()
            demo.fill(people)
        lines = [f"{role:<16} {user.email}" for role, user in people.items()]
        logins.parent.mkdir(exist_ok=True)
        logins.write_text(
            f"{settings.FRONTEND_URL}/login\nPassword for all: {password}\n\n"
            + "\n".join(lines)
            + "\n",
            encoding="utf-8",
        )
        self.stdout.write(self.style.SUCCESS(f"Done. The sign-ins are in {logins}"))
        self.stdout.write(f"{User.objects.count()} accounts in this database.")
