import getpass
import sys

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction

from apps.accounts.models import User
from apps.core.errors import Conflict
from apps.platform_admin.services import create_owner


class Command(BaseCommand):
    help = (
        "Make someone the Platform Owner, creating their account if needed. It asks for the "
        "password, which is never taken from the command line, where it would stay in the "
        "shell history and be visible to other users of the server."
    )

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument(
            "--allow-additional",
            action="store_true",
            help="Add another Owner although there already is one, for example for recovery.",
        )

    def handle(self, **options):
        try:
            if not sys.stdin.isatty():
                raise EOFError
            self.create(options["email"], options["allow_additional"])
        except EOFError as error:  # Windows reports an empty input as a terminal.
            raise CommandError(
                "Run this command in a terminal, so it can ask you questions."
            ) from error

    def create(self, email, allow_additional):
        email = email.strip().lower()
        try:
            validate_email(email)
        except ValidationError as error:
            raise CommandError("That is not a valid email address.") from error

        user = User.objects.filter(email=email).first()
        if user and not user.is_active:
            raise CommandError("This account is deactivated.")
        if user:
            self.stdout.write(f"{email} already has an account. It keeps its current password.")
            if input("Give this account complete control of the platform? Type yes: ") != "yes":
                raise CommandError("Cancelled.")
        else:
            name, password = self.ask_for_account(email)

        try:
            with transaction.atomic():
                new_account = user is None
                if new_account:
                    user = User.objects.create_user(email, password, full_name=name)
                create_owner(
                    user=user,
                    allow_additional=allow_additional,
                    operator=getpass.getuser(),
                    new_account=new_account,
                )
        except Conflict as error:
            raise CommandError(
                f"{error.detail} Use --allow-additional if you really want another one."
            ) from error
        self.stdout.write(self.style.SUCCESS(f"{email} is now a Platform Owner."))

    def ask_for_account(self, email):
        name = input("Full name: ").strip()
        if not name:
            raise CommandError("A name is required.")
        password = getpass.getpass("Password: ")
        if password != getpass.getpass("Password again: "):
            raise CommandError("The passwords are not the same.")
        try:
            validate_password(password, User(email=email, full_name=name))
        except ValidationError as error:
            raise CommandError("\n".join(error.messages)) from error
        return name, password
