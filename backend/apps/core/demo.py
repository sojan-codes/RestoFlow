"""Sample data for development. See the seed_demo command, and demo_data for its content."""

import random
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from django.core.files import File
from django.utils import timezone

from apps.access.models import BranchAssignment, Membership, Role
from apps.access.services import create_restaurant
from apps.accounts.models import User
from apps.billing.models import (
    Bill,
    BillCounter,
    BillingSettings,
    BillLine,
    Coupon,
    Discount,
    Payment,
)
from apps.billing.services import charges
from apps.discovery.services import refresh
from apps.inventory import services as stock
from apps.inventory.models import Ingredient, Purchase, RecipeLine, Supplier
from apps.menu.models import MenuCategory, MenuItem, Option, OptionGroup
from apps.menu.services import offers
from apps.orders.models import Order, OrderCounter, OrderItem, OrderItemOption, TableSession
from apps.platform_admin.models import PlatformStaff
from apps.reports.platform import collect
from apps.tables.models import DiningTable, Floor, TableQr
from apps.tenancy.context import tenant_context
from apps.tenancy.models import DAYS, Branch, Restaurant, RestaurantProfile
from apps.workforce.models import Expense, Salary, Shift, Task

from .demo_data import (
    CHOICES,
    EXPENSES,
    INGREDIENTS,
    PEOPLE,
    RECIPES,
    RESTAURANTS,
    SALARIES,
    SUPPLIERS,
    TASKS,
)
from .demo_guests import (
    create_guests,
    create_messages,
    create_program,
    create_requests,
    create_reviews,
    member_of,
)
from .demo_places import create_plans, create_site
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


def fill(people, count=None):
    PlatformStaff.objects.get_or_create(
        user=people["Platform Owner"], defaults={"role": PlatformStaff.Role.OWNER}
    )
    guests = create_guests()
    for index, data in enumerate(RESTAURANTS[:count]):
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
                create_plans(restaurant, branch)
            if index == 0:
                create_team(restaurant, branches[0], people)
                create_stock(restaurant, branches[0], people)
                create_plan(restaurant, branches[0], people)
            for branch in branches:
                if not Order.objects.filter(branch=branch).exists():
                    create_history(branch, busy=12 - index)
                if not Bill.objects.filter(branch=branch).exists():
                    create_payments(branch)
            if index == 0:
                create_program()
            create_reviews(restaurant, branches, guests, place=index)
            if index == 0:
                create_requests(restaurant, branches[0], people, guests)
                create_messages(restaurant, branches[0], people)
                create_site(restaurant, picture)
        refresh(restaurant.id)
    collect()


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
    rules = BillingSettings.current()
    if not rules.tax_rate:
        rules.tax_rate, rules.service_charge_rate = 13, 10
        rules.legal_name, rules.tax_number = f"{data['name']} (demo)", "000000000"
        rules.footer, rules.demo_payments = "Thank you. Feri aunuhos!", True
        rules.save()
        Discount.objects.create(restaurant=restaurant, name="Neighbours", kind="percent", value=10)
        Coupon.objects.create(
            restaurant=restaurant, code="NAMASTE", name="Welcome", kind="percent", value=15
        )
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


def create_payments(branch):
    """A paid bill for every finished visit, dated as the visit was.

    Written in bulk, because there are thousands. The sums come from the real rules.
    """
    dice = random.Random(branch.name)  # noqa: S311 - sample data, not a secret.
    rules = BillingSettings.current()
    owner = {"restaurant_id": branch.restaurant_id, "branch_id": branch.id}
    items = {}
    for item in OrderItem.objects.filter(
        branch=branch, order__status=Order.Status.COMPLETED
    ).select_related("order__session"):
        items.setdefault(item.order.session, []).append(item)
    bills, lines, payments = [], [], []
    for number, visit in enumerate(sorted(items, key=lambda v: v.opened_at), start=1):
        subtotal = sum(item.total for item in items[visit])
        service, tax, total = charges(subtotal, rules)
        bill = Bill(
            **owner,
            session=visit,
            number=number,
            business_day=branch.business_day(visit.opened_at),
            status=Bill.Status.PAID,
            currency="NPR",
            subtotal=subtotal,
            service_charge=service,
            tax=tax,
            total=total,
            service_charge_rate=rules.service_charge_rate,
            tax_name=rules.tax_name,
            tax_rate=rules.tax_rate,
            paid_at=visit.closed_at,
        )
        bills.append(bill)
        lines += [
            BillLine(**owner, bill=bill, order_item=i, quantity=i.quantity, amount=i.total)
            for i in items[visit]
        ]
        payments.append(
            Payment(
                **owner,
                bill=bill,
                method=dice.choice(["cash", "cash", "card"]),
                amount=total,
                currency="NPR",
                status=Payment.Status.VERIFIED,
                verified_at=visit.closed_at,
            )
        )
    for model, rows in ((Bill, bills), (BillLine, lines), (Payment, payments)):
        model.objects.bulk_create(rows, batch_size=500)
    for model in (Bill, Payment):  # Set by the database to now, when they were written.
        for row in bills if model is Bill else payments:
            row.created_at = row.paid_at if model is Bill else row.verified_at
        model.objects.bulk_update(
            bills if model is Bill else payments, ["created_at"], batch_size=500
        )
    BillCounter.objects.update_or_create(**owner, defaults={"last_number": len(bills)})


def create_stock(restaurant, branch, people):
    if Ingredient.objects.exists():
        return
    owner, actor = member_of(people, "Owner"), people["Owner"]
    rows = {}
    for name, unit, amount, limit, _ in INGREDIENTS:
        rows[name] = Ingredient.objects.create(restaurant=restaurant, name=name, unit=unit)
        stock.count(branch, rows[name].id, Decimal(amount), note="First count", actor=actor)
        level = stock.lock_level(branch, rows[name].id)
        level.low_stock_at = limit
        level.save()
    items = {item.name: item for item in MenuItem.objects.filter(is_archived=False)}
    RecipeLine.objects.bulk_create(
        RecipeLine(
            restaurant=restaurant,
            item=items[dish],
            ingredient=rows[name],
            quantity=Decimal(str(amount)),
        )
        for dish, uses in RECIPES.items()
        if dish in items
        for name, amount in uses.items()
    )
    prices = {name: Decimal(price) for name, _, _, _, price in INGREDIENTS}
    suppliers = [
        Supplier.objects.create(restaurant=restaurant, name=name, note=note, phone=phone)
        for name, note, phone in SUPPLIERS
    ]
    for supplier, wanted, arrived in (
        (suppliers[0], {"Rice": 25, "Lentils": 10}, True),
        (suppliers[1], {"Mutton": 8, "Chicken": 12}, False),
    ):
        purchase = stock.save_purchase(
            Purchase(restaurant=restaurant, branch=branch, supplier=supplier, created_by=owner),
            [
                {"ingredient": rows[n], "quantity": Decimal(q), "unit_cost": prices[n]}
                for n, q in wanted.items()
            ],
        )
        if arrived:
            stock.receive(purchase, actor)


def create_plan(restaurant, branch, people):
    if Shift.objects.exists():
        return
    here = {"restaurant": restaurant, "branch": branch}
    today, zone = branch.business_day(), ZoneInfo(branch.timezone)
    for ahead in range(7):
        day = today + timedelta(days=ahead)
        for name, start, end in (("Chef", 10, 19), ("Waiter", 12, 21), ("Cashier", 13, 22)):
            Shift.objects.create(
                **here,
                member=member_of(people, name),
                starts_at=datetime(day.year, day.month, day.day, start, tzinfo=zone),
                ends_at=datetime(day.year, day.month, day.day, end, tzinfo=zone),
            )
    for title, name in TASKS:
        Task.objects.create(
            **here, title=title, assigned_to=member_of(people, name) if name else None
        )
    for category, amount, ago, note, from_till in EXPENSES:
        Expense.objects.create(
            **here,
            category=category,
            amount=amount,
            spent_on=today - timedelta(days=ago),
            note=note,
            from_till=from_till,
            recorded_by=member_of(people, "Owner"),
        )
    for name, amount in SALARIES.items():
        Salary.objects.create(
            restaurant=restaurant,
            member=member_of(people, name),
            amount=amount,
            period="month",
            starts_on=today - timedelta(days=200),
        )
