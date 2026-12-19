from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils.text import slugify

from apps.access.services import create_restaurant
from apps.accounts.models import User
from apps.tenancy.models import Restaurant


class Command(BaseCommand):
    help = (
        "Create the one restaurant of an installation with SINGLE_RESTAURANT=true. Its owner "
        "must have an account already, for example from create_platform_owner."
    )

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True)
        parser.add_argument("--owner", required=True, help="Email of the owner's account")
        parser.add_argument("--slug", help="The web address, such as himal-kitchen")

    def handle(self, **options):
        if not settings.SINGLE_RESTAURANT:
            raise CommandError("This is only for installations with SINGLE_RESTAURANT=true.")
        if Restaurant.objects.exists():
            raise CommandError("There is a restaurant already.")
        email = options["owner"].strip().lower()
        owner = User.objects.filter(email=email, is_active=True).first()
        if owner is None:
            raise CommandError("No active account uses this email.")
        slug = slugify(options["slug"] or options["name"])[:50].strip("-") or "restaurant"
        restaurant = create_restaurant(name=options["name"], slug=slug, owner=owner)
        self.stdout.write(
            self.style.SUCCESS(f"{restaurant.name} is ready at {settings.FRONTEND_URL}/r/{slug}")
        )
