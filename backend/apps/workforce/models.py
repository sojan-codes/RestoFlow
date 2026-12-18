from django.db import models

from apps.access.models import Membership
from apps.tenancy.models import BranchModel, TenantModel


def money(**options):
    return models.DecimalField(max_digits=12, decimal_places=2, **options)


def member_link(**options):
    return models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", db_constraint=False, **options
    )


class Shift(BranchModel):
    member = member_link()
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    note = models.CharField(max_length=200, blank=True)
    clocked_in_at = models.DateTimeField(null=True)
    clocked_out_at = models.DateTimeField(null=True)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(ends_at__gt=models.F("starts_at")), name="shift_times_valid"
            ),
        ]
        indexes = [models.Index(fields=["branch", "starts_at"], name="shift_by_time")]


class Task(BranchModel):
    title = models.CharField(max_length=150)
    note = models.TextField(max_length=1000, blank=True)
    assigned_to = member_link(null=True, blank=True)  # Nobody means: whoever has time.
    due_at = models.DateTimeField(null=True, blank=True)
    done_at = models.DateTimeField(null=True)
    done_by = member_link(null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Expense(BranchModel):
    """Spending other than ingredients, which are purchases, and pay."""

    class Category(models.TextChoices):
        RENT = "rent"
        UTILITIES = "utilities"
        SUPPLIES = "supplies"
        REPAIRS = "repairs"
        MARKETING = "marketing"
        TRANSPORT = "transport"
        FEES = "fees"
        OTHER = "other"

    category = models.CharField(max_length=20, choices=Category.choices)
    amount = money()
    spent_on = models.DateField()
    note = models.CharField(max_length=200, blank=True)
    # Taken out of the till, so the shift report expects less cash.
    from_till = models.BooleanField(default=False)
    recorded_by = member_link(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="expense_valid"),
        ]
        indexes = [models.Index(fields=["branch", "spent_on"], name="expense_by_day")]


class ShiftReport(BranchModel):
    """The end of a business day: what the books say, and what was in the till."""

    business_day = models.DateField()
    opening_cash = money(default=0)
    expected_cash = money()
    counted_cash = money()
    note = models.TextField(max_length=2000, blank=True)
    figures = models.JSONField(default=dict)  # As they were when the day was closed.
    submitted_by = member_link()
    submitted_at = models.DateTimeField(auto_now=True)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(fields=["branch", "business_day"], name="shift_report_once"),
        ]


class Salary(TenantModel):
    """What someone earns from a date on. A raise is a new row, so the past stays."""

    class Period(models.TextChoices):
        MONTH = "month"
        DAY = "day"
        HOUR = "hour"

    member = member_link()
    amount = money()
    period = models.CharField(max_length=10, choices=Period.choices)
    starts_on = models.DateField()

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["member", "starts_on"], name="salary_once_a_day"),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="salary_valid"),
        ]


class SalaryPayment(TenantModel):
    append_only = True

    member = member_link()
    amount = money()
    period_start = models.DateField()
    period_end = models.DateField()
    paid_on = models.DateField()
    note = models.CharField(max_length=200, blank=True)
    recorded_by = member_link()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(amount__gt=0, period_end__gte=models.F("period_start")),
                name="salary_payment_valid",
            ),
        ]
