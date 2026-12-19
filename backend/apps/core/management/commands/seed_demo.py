import secrets
from pathlib import Path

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

    def add_arguments(self, parser):
        parser.add_argument(
            "--logins",
            type=Path,
            default=settings.BASE_DIR.parent / ".local" / "demo-logins.txt",
            help="File to write the sign-ins to",
        )
        parser.add_argument(
            "--restaurants", type=int, help="Only the first few restaurants, which is faster"
        )

    def handle(self, *, logins, restaurants, **options):
        if not settings.DEBUG:
            raise CommandError("This is only for development.")
        password = secrets.token_urlsafe(12)
        with transaction.atomic():
            people = demo.create_people()
            for user in people.values():
                user.set_password(password)  # Ends earlier demo sessions.
                user.save()
            demo.fill(people, restaurants)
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
