"""Sample data for development. See the seed_demo command."""

from apps.access.models import BranchAssignment, Membership, Role
from apps.access.services import create_restaurant
from apps.accounts.models import User
from apps.platform_admin.models import PlatformStaff
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Restaurant

SLUG = "himal-kitchen"
PEOPLE = {
    "Platform Owner": ("platform@demo.test", "Pema Platform"),
    "Owner": ("owner@demo.test", "Asha Owner"),
    "Manager": ("manager@demo.test", "Milan Manager"),
    "Waiter": ("waiter@demo.test", "Wangmo Waiter"),
    "Cashier": ("cashier@demo.test", "Chandra Cashier"),
    "Chef": ("chef@demo.test", "Karma Chef"),
    "Receptionist": ("reception@demo.test", "Rina Reception"),
    "Customer": ("customer@demo.test", "Kiran Customer"),
}


def create_people():
    people = {}
    for role, (email, name) in PEOPLE.items():
        people[role] = User.objects.filter(email=email).first() or User.objects.create_user(
            email, full_name=name
        )
    return people


def fill(people):
    PlatformStaff.objects.get_or_create(
        user=people["Platform Owner"], defaults={"role": PlatformStaff.Role.OWNER}
    )
    restaurant = Restaurant.objects.filter(slug=SLUG).first() or create_restaurant(
        name="Himal Kitchen", slug=SLUG, owner=people["Owner"], branch_name="Thamel"
    )
    with tenant_context(restaurant.id):
        main = Branch.objects.order_by("id").first()
        Branch.objects.get_or_create(
            restaurant=restaurant, name="Patan", defaults={"address": "Mangal Bazaar, Lalitpur"}
        )
        for name in ("Manager", "Waiter", "Cashier", "Chef", "Receptionist"):
            member, created = Membership.objects.get_or_create(
                restaurant=restaurant, user=people[name]
            )
            role = Role.objects.filter(name=name).first()
            if created and role:
                BranchAssignment.objects.create(
                    restaurant=restaurant, membership=member, role=role, branch=main
                )
