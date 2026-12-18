"""Sample data for development. See the seed_demo command."""

from apps.access.models import BranchAssignment, Membership, Role
from apps.access.services import create_restaurant
from apps.accounts.models import User
from apps.menu.models import MenuCategory, MenuItem, Option, OptionGroup
from apps.platform_admin.models import PlatformStaff
from apps.tables.models import DiningTable, Floor, TableQr
from apps.tenancy.context import tenant_context
from apps.tenancy.models import DAYS, Branch, Restaurant, RestaurantProfile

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

# Category: [(dish, description, price, {choice: [(option, price change)]})]
MENU = {
    "Starters": [
        ("Aloo sadeko", "Spiced potato salad with mustard oil and coriander", 160, {}),
        ("Chicken choila", "Grilled chicken, marinated the Newari way", 320, {}),
        ("Bhatmas sadeko", "Roasted soybeans with ginger, garlic and chilli", 140, {}),
    ],
    "Momo": [
        ("Buff momo", "Ten pieces with tomato and sesame achar", 180, {"Style": "momo"}),
        ("Chicken momo", "Ten pieces with tomato and sesame achar", 200, {"Style": "momo"}),
        ("Vegetable momo", "Cabbage, carrot and paneer", 160, {"Style": "momo"}),
    ],
    "Mains": [
        ("Dal bhat", "Rice, lentils, seasonal vegetables, pickle and papad", 350, {"Add": "dal"}),
        ("Thakali set", "Rice or dhido with mutton curry, gundruk and ghee", 620, {}),
        ("Chicken chow mein", "Wok-fried noodles with vegetables", 260, {}),
        ("Thukpa", "Noodle soup from the mountains", 280, {}),
    ],
    "Sweets": [
        ("Sel roti", "Two rings of sweet rice bread", 120, {}),
        ("Juju dhau", "King curd from Bhaktapur, in a clay bowl", 150, {}),
    ],
    "Drinks": [
        ("Masala tea", "", 60, {}),
        ("Lassi", "", 140, {"Taste": "lassi"}),
        ("Fresh lime soda", "", 120, {}),
    ],
}
CHOICES = {
    "momo": (1, 1, [("Steamed", 0), ("Fried", 30), ("Jhol, in soup", 50)]),
    "dal": (0, 3, [("Chicken curry", 180), ("Mutton curry", 280), ("Extra ghee", 40)]),
    "lassi": (1, 1, [("Sweet", 0), ("Salted", 0), ("Mango", 40)]),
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
        if not MenuItem.objects.exists():
            describe(restaurant, main)
            create_menu(restaurant)
            create_tables(restaurant, main)


def describe(restaurant, branch):
    restaurant.city, restaurant.cuisines = "Kathmandu", ["newari", "thakali", "momo"]
    restaurant.is_listed = True
    restaurant.save()
    profile = RestaurantProfile.current()
    profile.description = (
        "Food from the hills around the valley, cooked slowly and served in brass. "
        "Upstairs there is a terrace with a view of the old town."
    )
    profile.phone, profile.email = "+977 1 5550000", "hello@himal.test"
    profile.save()
    branch.address, branch.phone = "Chaksibari Marg, Thamel, Kathmandu", "+977 1 5550001"
    branch.opening_hours = {day: [["10:00", "22:30"]] for day in DAYS}
    branch.save()


def create_menu(restaurant):
    for position, (category_name, dishes) in enumerate(MENU.items()):
        category = MenuCategory.objects.create(
            restaurant=restaurant, name=category_name, position=position
        )
        for place, (name, description, price, choices) in enumerate(dishes):
            item = MenuItem.objects.create(
                restaurant=restaurant,
                category=category,
                name=name,
                description=description,
                price=price,
                position=place,
            )
            for choice, key in choices.items():
                least, most, options = CHOICES[key]
                group = OptionGroup.objects.create(
                    restaurant=restaurant,
                    item=item,
                    name=choice,
                    min_choices=least,
                    max_choices=most,
                )
                for order, (option, change) in enumerate(options):
                    Option.objects.create(
                        restaurant=restaurant,
                        group=group,
                        name=option,
                        price_change=change,
                        position=order,
                    )


def create_tables(restaurant, branch):
    floors = {"Ground floor": [2, 2, 4, 4, 6, 8], "Terrace": [2, 2, 4, 4]}
    number = 0
    for position, (name, seats) in enumerate(floors.items()):
        floor = Floor.objects.create(
            restaurant=restaurant, branch=branch, name=name, position=position
        )
        for count in seats:
            number += 1
            table = DiningTable.objects.create(
                restaurant=restaurant, branch=branch, floor=floor, label=f"{number}", seats=count
            )
            TableQr.for_table(table)
