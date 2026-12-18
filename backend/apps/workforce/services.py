"""Closing a day, and what people are owed."""

from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce

from apps.billing.models import Bill, Payment, Refund
from apps.orders.models import Order

from .models import Expense, Salary

ZERO = Decimal("0.00")


def total(rows, field="amount", **filters):
    return rows.filter(**filters).aggregate(total=Coalesce(Sum(field), ZERO))["total"]


def day_figures(branch, day):
    """What the books say about one business day.

    Pretend payments are left out of every sum of money, and shown only as what they are.
    """
    start, end = branch.day_bounds(day)
    payments = Payment.objects.filter(
        branch=branch, status=Payment.Status.VERIFIED, verified_at__gte=start, verified_at__lt=end
    )
    real = payments.filter(is_simulated=False)
    refunds = Refund.objects.filter(
        branch=branch, created_at__gte=start, created_at__lt=end, payment__is_simulated=False
    )
    bills = Bill.objects.filter(branch=branch, business_day=day).exclude(status=Bill.Status.VOID)
    orders = Order.objects.filter(branch=branch, business_day=day).aggregate(
        made=Count("id", filter=~Q(status=Order.Status.CANCELLED)),
        cancelled=Count("id", filter=Q(status=Order.Status.CANCELLED)),
    )
    expenses = Expense.objects.filter(branch=branch, spent_on=day)
    open_bills = [bill for bill in bills.filter(status=Bill.Status.OPEN)]
    return {
        "orders": orders["made"],
        "cancelled_orders": orders["cancelled"],
        "bills": bills.count(),
        "open_bills": len(open_bills),
        "discounts": total(bills, "discount"),
        "tax": total(bills, "tax"),
        "cash": total(real, method=Payment.Method.CASH),
        "card": total(real, method=Payment.Method.CARD),
        "online": total(real, method=Payment.Method.ONLINE),
        "refunds": total(refunds),
        "cash_refunds": total(refunds, payment__method=Payment.Method.CASH),
        "expenses": total(expenses),
        "till_expenses": total(expenses, from_till=True),
        "simulated": total(payments, is_simulated=True),
    }


def expected_cash(figures, opening_cash):
    return opening_cash + figures["cash"] - figures["cash_refunds"] - figures["till_expenses"]


def current_salaries(day):
    """{member ID: salary} as it applies on a day."""
    found = {}
    for salary in Salary.objects.filter(starts_on__lte=day).order_by("starts_on"):
        found[salary.member_id] = salary
    return found
