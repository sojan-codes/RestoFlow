"""Sample data for development. See the seed_demo command, and demo_data for its content."""

import random
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.core.files import File
from django.utils import timezone

from apps.access.models import BranchAssignment, Membership, Role
from apps.access.services import create_restaurant
from apps.accounts.models import User
from apps.discovery.services import refresh
from apps.menu.models import MenuCategory, MenuItem, Option, OptionGroup
from apps.menu.services import offers
from apps.orders.models import Order, OrderCounter, OrderItem, OrderItemOption, TableSession
from apps.platform_admin.models import PlatformStaff
from apps.tables.models import DiningTable, Floor, TableQr
from apps.tenancy.context import tenant_context
from apps.tenancy.models import DAYS, Branch, Restaurant, RestaurantProfile

from .demo_data import CHOICES, PEOPLE, RESTAURANTS
from .images import store_image

PICTURES = Path(__file__).parent / "demo_images"
FLOORS = {"Ground floor": [2, 2, 4, 4, 6, 8], "Terrace": [2, 2, 4, 4]}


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
    for index, data in enumerate(RESTAURANTS):
        owner = people["Owner" if index == 0 else "Owner of others"]
        restaurant = Restaurant.objects.filter(slug=data["slug"]).first() or create_restaurant(
            name=data["name"], slug=data["slug"], owner=owner, branch_name=data["branches"][0][0]
        )
        with tenant_context(restaurant.id):
            branches = describe(restaurant, data)
            create_menu(restaurant, data["menu"])
            for branch in branches:
                if not Floor.objects.filter(branch=branch).exists():
                    create_tables(restaurant, branch)
            if index == 0:
                create_team(restaurant, branches[0], people)
            for branch in branches:
                if not Order.objects.filter(branch=branch).exists():
                    create_history(branch, busy=12 - index)
        refresh(restaurant.id)


def picture(name, restaurant, **options):
    if not name:
        return ""
    with (PICTURES / f"{name}.webp").open("rb") as file:
        return store_image(File(file), restaurant_id=restaurant.id, **options)


def describe(restaurant, data):
    restaurant.city, restaurant.cuisines = data["city"], data["cuisines"]
    restaurant.is_listed = True
    if not restaurant.cover_image:
        restaurant.cover_image = picture(data["cover"], restaurant, longest_side=1800)
    restaurant.save()
    profile = RestaurantProfile.current()
    profile.description = data["description"]
    profile.phone, profile.email = "+977 1 5550000", f"hello@{data['slug']}.test"
    profile.save()
    branches = []
    for name, address, latitude, longitude, pickup in data["branches"]:
        branch, _ = Branch.objects.update_or_create(
            restaurant=restaurant,
            name=name,
            defaults={
                "address": address,
                "phone": "+977 1 5550001",
                "latitude": latitude,
                "longitude": longitude,
                "accepts_pickup": pickup,
                # Open nearly always, so the demo can be tried at any hour.
                "opening_hours": {day: [["07:00", "23:59"]] for day in DAYS},
            },
        )
        branches.append(branch)
    return branches


def create_team(restaurant, branch, people):
    for name in ("Manager", "Waiter", "Cashier", "Chef", "Receptionist"):
        member, created = Membership.objects.get_or_create(restaurant=restaurant, user=people[name])
        role = Role.objects.filter(name=name).first()
        if created and role:
            BranchAssignment.objects.create(
                restaurant=restaurant, membership=member, role=role, branch=branch
            )


def create_menu(restaurant, menu):
    for position, (category_name, dishes) in enumerate(menu.items()):
        category, _ = MenuCategory.objects.get_or_create(
            restaurant=restaurant,
            name=category_name,
            is_archived=False,
            defaults={"position": position},
        )
        for place, (name, description, price, image, choices) in enumerate(dishes):
            item, created = MenuItem.objects.get_or_create(
                restaurant=restaurant,
                name=name,
                is_archived=False,
                defaults={
                    "category": category,
                    "description": description,
                    "price": price,
                    "position": place,
                },
            )
            if image and not item.image:
                item.image = picture(image, restaurant)
                item.save()
            if created:
                create_choices(item, choices)


def create_choices(item, keys):
    for position, key in enumerate(keys):
        name, least, most, options = CHOICES[key]
        group = OptionGroup.objects.create(
            restaurant_id=item.restaurant_id,
            item=item,
            name=name,
            min_choices=least,
            max_choices=most,
            position=position,
        )
        Option.objects.bulk_create(
            Option(
                restaurant_id=item.restaurant_id,
                group=group,
                name=option,
                price_change=change,
                position=order,
            )
            for order, (option, change) in enumerate(options)
        )


def create_tables(restaurant, branch):
    number = 0
    for position, (name, seats) in enumerate(FLOORS.items()):
        floor = Floor.objects.create(
            restaurant=restaurant, branch=branch, name=name, position=position
        )
        for count in seats:
            number += 1
            table = DiningTable.objects.create(
                restaurant=restaurant, branch=branch, floor=floor, label=f"{number}", seats=count
            )
            TableQr.for_table(table)


# Guests come at lunch and in the evening.
HOURS = [11, 12, 12, 13, 13, 14, 17, 18, 18, 19, 19, 19, 20, 20, 21]


def create_history(branch, *, busy, days=35):
    """Finished visits of the last weeks, up to an hour ago. The same on every run."""
    dice = random.Random(branch.name)  # noqa: S311 - sample data, not a secret.
    owner = {"restaurant_id": branch.restaurant_id, "branch_id": branch.id}
    menu = [offer for offer in offers(branch) if offer.is_available]
    # Some dishes are simply more popular.
    weights = [1 / (1 + dice.randrange(8)) for _ in menu]
    tables = list(DiningTable.objects.filter(branch=branch, is_archived=False))
    zone, now = ZoneInfo(branch.timezone), timezone.now()
    today = branch.business_day(now)
    for back in range(days, -1, -1):
        day = today - timedelta(days=back)
        weekend = 1.5 if day.weekday() in (4, 5) else 1
        moments = sorted(
            datetime(
                day.year, day.month, day.day, dice.choice(HOURS), dice.randrange(60), tzinfo=zone
            )
            for _ in range(round(busy * weekend * dice.uniform(0.7, 1.2)))
        )
        number = 0
        for moment in moments:
            if moment > now - timedelta(hours=1):
                continue
            number += 1
            visit = TableSession.objects.create(
                **owner, table=dice.choice(tables), closed_at=moment + timedelta(minutes=70)
            )
            TableSession.objects.filter(id=visit.id).update(opened_at=moment)
            ready = moment + timedelta(minutes=dice.randint(9, 28))
            order = Order.objects.create(
                **owner,
                session=visit,
                business_day=day,
                number=number,
                status=Order.Status.COMPLETED,
                started_at=moment + timedelta(minutes=3),
                ready_at=ready,
                served_at=ready + timedelta(minutes=3),
            )
            Order.objects.filter(id=order.id).update(placed_at=moment)
            chosen = dice.choices(menu, weights, k=dice.randint(2, 5))
            for offer in {choice.item.id: choice for choice in chosen}.values():
                add_dish(order, owner, offer, dice)
        if number:
            OrderCounter.objects.create(**owner, business_day=day, last_number=number)


def add_dish(order, owner, offer, dice):
    options = [
        dice.choice(list(group.options.all()))
        for group in offer.item.option_groups.all()
        if group.min_choices
    ]
    row = OrderItem.objects.create(
        **owner,
        order=order,
        item=offer.item,
        name=offer.item.name,
        unit_price=offer.price + sum(option.price_change for option in options),
        quantity=dice.choice([1, 1, 1, 2, 2, 3]),
        status=OrderItem.Status.SERVED,
    )
    OrderItemOption.objects.bulk_create(
        OrderItemOption(
            **owner,
            order_item=row,
            option_id=option.id,
            name=option.name,
            price_change=option.price_change,
        )
        for option in options
    )
