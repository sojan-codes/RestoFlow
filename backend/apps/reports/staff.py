"""What each person did in a period. Facts for a conversation, not a ranking."""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, F, Q, Sum
from django.utils import timezone

from apps.access.models import Membership
from apps.billing.models import ZERO, Payment
from apps.orders.models import Order, OrderItem, TableSession
from apps.workforce.models import Shift, Task

LATE_AFTER = timedelta(minutes=5)
HOUR = timedelta(hours=1)


def _hours(length):
    return round(Decimal(length / HOUR), 1)


def _new():
    return {
        "shifts": 0,
        "missed": 0,
        "late": 0,
        "planned": timedelta(),
        "worked": timedelta(),
        "tasks_done": 0,
        "orders_taken": 0,
        "parties": 0,
        "served_value": ZERO,
        "payments": 0,
    }


def report(branches, first, last):
    people = defaultdict(_new)
    now = timezone.now()
    for branch in branches:
        start, end = branch.day_bounds(first, last)

        def within(field, start=start, end=end):
            return {f"{field}__gte": start, f"{field}__lt": end}

        here = {"branch": branch}
        for shift in Shift.objects.filter(**here, **within("starts_at"), ends_at__lte=now):
            row = people[shift.member_id]
            row["shifts"] += 1
            row["planned"] += shift.ends_at - shift.starts_at
            if shift.clocked_in_at is None:
                row["missed"] += 1
                continue
            row["late"] += shift.clocked_in_at > shift.starts_at + LATE_AFTER
            # Someone who forgot to clock out counts until the planned end.
            row["worked"] += max(
                (shift.clocked_out_at or shift.ends_at) - shift.clocked_in_at, timedelta()
            )
        visits = TableSession.objects.filter(**here, **within("opened_at"), waiter__isnull=False)
        counts = (
            ("tasks_done", Task.objects.filter(**here, **within("done_at")), "done_by"),
            (
                "orders_taken",
                Order.objects.filter(**here, **within("placed_at")).exclude(
                    status=Order.Status.CANCELLED
                ),
                "member",
            ),
            ("parties", visits, "waiter"),
            (
                "payments",
                Payment.objects.filter(
                    **here, **within("verified_at"), status=Payment.Status.VERIFIED
                ),
                "member",
            ),
        )
        for key, rows, who in counts:
            found = rows.filter(~Q(**{who: None})).values_list(who).annotate(n=Count("id"))
            for member_id, count in found.order_by():
                people[member_id][key] += count
        served = (
            OrderItem.objects.filter(order__session__in=visits)
            .exclude(status=OrderItem.Status.CANCELLED)
            .values_list("order__session__waiter")
            .annotate(n=Sum(F("unit_price") * F("quantity")))
            .order_by()
        )
        for member_id, value in served:
            people[member_id]["served_value"] += value
    members = Membership.objects.filter(id__in=people).select_related("user")
    results = [
        {
            **people[member.id],
            "id": member.id,
            "name": member.user.full_name,
            "planned": _hours(people[member.id]["planned"]),
            "worked": _hours(people[member.id]["worked"]),
        }
        for member in members
    ]
    return sorted(results, key=lambda row: row["name"].casefold())
