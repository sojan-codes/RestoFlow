from django.db import models

from apps.access.models import Membership
from apps.billing.models import Bill
from apps.orders.models import Customer, TableSession
from apps.tables.models import DiningTable
from apps.tenancy.context import current_restaurant_id
from apps.tenancy.models import BranchModel, Plan, TenantModel


def member_link(**options):
    return models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        db_constraint=False,
        **options,
    )


def customer_link(**options):
    return models.ForeignKey(
        Customer, on_delete=models.PROTECT, related_name="+", db_constraint=False, **options
    )


class Reservation(BranchModel):
    class Status(models.TextChoices):
        REQUESTED = "requested"
        CONFIRMED = "confirmed"
        DECLINED = "declined"
        CANCELLED = "cancelled"
        SEATED = "seated"
        NO_SHOW = "no_show"

    customer = customer_link(null=True)  # Empty when staff wrote it down for someone.
    table = models.ForeignKey(
        DiningTable, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=30)
    party_size = models.PositiveSmallIntegerField()
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED)
    note = models.CharField(max_length=300, blank=True)  # From the guest.
    answer = models.CharField(max_length=300, blank=True)  # To the guest.
    handled_by = member_link()
    created_at = models.DateTimeField(auto_now_add=True)

    EXPECTED = (Status.REQUESTED, Status.CONFIRMED)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(ends_at__gt=models.F("starts_at"), party_size__gte=1),
                name="reservation_valid",
            ),
        ]
        indexes = [models.Index(fields=["branch", "starts_at"], name="reservation_by_time")]


class Review(BranchModel):
    """What a customer thought of one visit. Only people who really ordered can write one."""

    session = models.ForeignKey(
        TableSession, on_delete=models.PROTECT, related_name="reviews", db_constraint=False
    )
    customer = customer_link()
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(max_length=1000, blank=True)
    is_hidden = models.BooleanField(default=False)
    reply = models.TextField(max_length=1000, blank=True)
    replied_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(fields=["session", "customer"], name="review_once"),
            models.CheckConstraint(
                condition=models.Q(rating__range=(1, 5)), name="review_rating_valid"
            ),
        ]


class Complaint(BranchModel):
    class Status(models.TextChoices):
        OPEN = "open"
        IN_PROGRESS = "in_progress"
        RESOLVED = "resolved"

    customer = customer_link(null=True)
    session = models.ForeignKey(
        TableSession, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    name = models.CharField(max_length=100, blank=True)  # When staff wrote it down.
    body = models.TextField(max_length=2000)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    assigned_to = member_link()
    resolution = models.TextField(max_length=2000, blank=True)  # The customer reads this.
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True)


class LoyaltyProgram(TenantModel):
    """The rules. One row, made when first needed, and switched off until the owner decides."""

    is_active = models.BooleanField(default=False)
    points_per_100 = models.PositiveSmallIntegerField(default=1)
    point_value = models.DecimalField(max_digits=8, decimal_places=2, default=1)
    minimum_points = models.PositiveIntegerField(default=50)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["restaurant"], name="loyalty_program_once"),
        ]

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(restaurant_id=current_restaurant_id())[0]

    @property
    def is_running(self):
        return self.is_active and self.restaurant.has_feature(Plan.Feature.LOYALTY)


class LoyaltyEntry(TenantModel):
    """Points earned or spent. The balance is their sum."""

    append_only = True

    class Reason(models.TextChoices):
        EARNED = "earned"
        SPENT = "spent"
        RETURNED = "returned"  # The bill they were spent on was cancelled.
        REFUNDED = "refunded"  # Taken back, because the money they came from was given back.
        ADJUSTED = "adjusted"

    customer = customer_link()
    points = models.IntegerField()
    reason = models.CharField(max_length=20, choices=Reason.choices)
    bill = models.ForeignKey(
        Bill, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            # A bill gives points once, however often it is looked at.
            models.UniqueConstraint(
                fields=["customer", "bill"],
                condition=models.Q(reason="earned"),
                name="loyalty_earned_once",
            ),
        ]
