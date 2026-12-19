import getpass

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts import two_factor
from apps.accounts.models import User
from apps.accounts.tasks import send_two_factor_email
from apps.audit.log import Action, record


class Command(BaseCommand):
    help = (
        "Switch off two-factor sign-in for someone who lost both their phone and their recovery "
        "codes. Verify who they are first. They are told by email, and the audit log keeps it."
    )

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)

    def handle(self, **options):
        user = User.objects.filter(email=options["email"].strip().lower()).first()
        if user is None or not two_factor.is_on(user):
            raise CommandError("No account with two-factor sign-in uses this email.")
        with transaction.atomic():
            two_factor.switch_off(user)
            record(Action.TWO_FACTOR_RESET, actor=None, target=user, operator=getpass.getuser())
            send_two_factor_email.enqueue(email=user.email, what="reset")
        self.stdout.write(self.style.SUCCESS("Done. They can sign in with their password now."))
