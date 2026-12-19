"""What came in and what went out, by branch and by business day.

Money counts when it really moved: verified payments less refunds, on the day they happened.
Pretend payments are in none of the sums. The tax inside the money belongs to the state, so
it is taken out before anything is called revenue.
"""

from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count, DateField, DateTimeField, F, Func, Sum, Value
from django.db.models.functions import Cast, ExtractHour, NullIf

from apps.billing.models import ZERO, Bill, Payment, Refund
from apps.billing.services import money
from apps.inventory.models import Purchase
from apps.orders.models import Order, OrderItem
from apps.workforce.models import Expense, SalaryPayment

COSTS = ("purchases", "expenses")
KEYS = (
    "cash",
    "card",
    "online",
    "refunds",
    "income",
    "tax",
    "revenue",
    *COSTS,
    "discounts",
    "simulated",
)
COUNTS = ("orders", "bills")
TOP = 10


def business_day(field, branch):
    """In SQL, the same as Branch.business_day() in Python."""
    start = timedelta(hours=branch.day_starts_at.hour, minutes=branch.day_starts_at.minute)
    local = Func(
        Value(branch.timezone), F(field), function="timezone", output_field=DateTimeField()
    )
    return Cast(
        Func(local, Value(start), template="(%(expressions)s)", arg_joiner=" - "), DateField()
    )


def total(rows, expression="amount"):
    return rows.aggregate(n=Sum(expression))["n"] or ZERO


def by_day(rows, day, amount="amount"):
    return dict(rows.annotate(on=day).values_list("on").annotate(n=Sum(amount)).order_by())


def branch_report(branch, first, last):
    """(figures, {day: [income, spending]}) of one branch."""
    start, end = branch.day_bounds(first, last)
    paid = Payment.objects.filter(
        branch=branch,
        status=Payment.Status.VERIFIED,
        verified_at__gte=start,
        verified_at__lt=end,
    )
    real = paid.filter(is_simulated=False)
    back = Refund.objects.filter(
        branch=branch, created_at__gte=start, created_at__lt=end, payment__is_simulated=False
    )
    bills = Bill.objects.filter(branch=branch, business_day__range=(first, last)).exclude(
        status=Bill.Status.VOID
    )
    bought = Purchase.objects.filter(
        branch=branch, status=Purchase.Status.RECEIVED, business_day__range=(first, last)
    )
    spent = Expense.objects.filter(branch=branch, spent_on__range=(first, last))

    figures = {method: total(real.filter(method=method)) for method in ("cash", "card", "online")}
    figures["refunds"] = total(back)
    figures["income"] = figures["cash"] + figures["card"] + figures["online"] - figures["refunds"]
    # The share of each payment that is tax, as on its bill.
    figures["tax"] = money(
        total(real, F("amount") * F("bill__tax") / NullIf(F("bill__total"), ZERO))
        - total(
            back, F("amount") * F("payment__bill__tax") / NullIf(F("payment__bill__total"), ZERO)
        )
    )
    figures["revenue"] = figures["income"] - figures["tax"]
    figures["purchases"] = total(bought, "total")
    figures["expenses"] = total(spent)
    figures["discounts"] = total(bills, "discount")
    figures["simulated"] = total(paid.filter(is_simulated=True))
    figures["bills"] = bills.count()
    figures["orders"] = (
        Order.objects.filter(branch=branch, business_day__range=(first, last))
        .exclude(status=Order.Status.CANCELLED)
        .count()
    )

    days = defaultdict(lambda: [ZERO, ZERO])
    for day, amount in by_day(real, business_day("verified_at", branch)).items():
        days[day][0] += amount
    for day, amount in by_day(back, business_day("created_at", branch)).items():
        days[day][0] -= amount
    for day, amount in by_day(bought, F("business_day"), "total").items():
        days[day][1] += amount
    for day, amount in by_day(spent, F("spent_on")).items():
        days[day][1] += amount
    return figures, days


def add_up(all_figures):
    result = dict.fromkeys(KEYS, ZERO) | dict.fromkeys(COUNTS, 0)
    for figures in all_figures:
        for key in result:
            result[key] += figures[key]
    return result


def finish(figures, pay=None):
    """The sums that follow from the others. Pay is None where it must not or cannot be known."""
    figures["pay"] = pay
    figures["spending"] = sum((figures[key] for key in COSTS), ZERO) + (pay or ZERO)
    figures["profit"] = figures["revenue"] - figures["spending"]
    figures["average_bill"] = (
        money(figures["income"] / figures["bills"]) if figures["bills"] else None
    )
    return figures


def pay_total(first, last):
    """Pay belongs to the whole restaurant, because people work at several branches."""
    return total(SalaryPayment.objects.filter(paid_on__range=(first, last)))


def period_before(first, last):
    """The same number of days, just before."""
    length = last - first + timedelta(days=1)
    return first - length, last - length


def report(branches, first, last, *, with_pay):
    earlier = period_before(first, last)
    rows, all_days = [], defaultdict(lambda: [ZERO, ZERO])
    for branch in branches:
        figures, days = branch_report(branch, first, last)
        previous, _ = branch_report(branch, *earlier)
        rows.append({"branch": branch, "figures": figures, "previous": previous})
        for day, (income, spending) in days.items():
            all_days[day][0] += income
            all_days[day][1] += spending
    pay, pay_before = (pay_total(first, last), pay_total(*earlier)) if with_pay else (None, None)
    length = (last - first).days + 1
    result = {
        "first": first,
        "last": last,
        "previous_first": earlier[0],
        "previous_last": earlier[1],
        "total": finish(add_up(row["figures"] for row in rows), pay),
        "previous": finish(add_up(row["previous"] for row in rows), pay_before),
        "days": [
            {"day": day, "income": all_days[day][0], "spending": all_days[day][1]}
            for day in (first + timedelta(days=n) for n in range(length))
        ],
        "expenses": list(
            Expense.objects.filter(branch__in=branches, spent_on__range=(first, last))
            .values("category")
            .annotate(amount=Sum("amount"))
            .order_by("-amount")
        ),
        "dishes": list(best_dishes(branches, first, last)),
        "hours": busy_hours(branches, first, last),
    }
    for row in rows:
        finish(row["figures"])
        finish(row["previous"])
    return result | {
        "branches": [
            {"id": row["branch"].id, "name": row["branch"].name}
            | {"figures": row["figures"], "previous": row["previous"]}
            for row in rows
        ]
    }


def sold(branches, first, last):
    return OrderItem.objects.filter(
        branch__in=branches, order__business_day__range=(first, last)
    ).exclude(status=OrderItem.Status.CANCELLED)


def best_dishes(branches, first, last):
    """By what they were sold for, before discounts."""
    return (
        sold(branches, first, last)
        .values("item_id")
        .annotate(
            name=F("item__name"),
            sold=Sum("quantity"),
            value=Sum(F("unit_price") * F("quantity")),
        )
        .order_by("-value")[:TOP]
    )


def busy_hours(branches, first, last):
    """How many orders came in each hour of the day, on the branches' own clocks."""
    hours = [0] * 24
    for branch in branches:
        rows = (
            Order.objects.filter(branch=branch, business_day__range=(first, last))
            .exclude(status=Order.Status.CANCELLED)
            .annotate(hour=ExtractHour("placed_at", tzinfo=ZoneInfo(branch.timezone)))
            .values_list("hour")
            .annotate(n=Count("id"))
            .order_by()
        )
        for hour, count in rows:
            hours[hour] += count
    return hours
