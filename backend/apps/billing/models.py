from decimal import Decimal

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models.functions import Upper

from apps.access.models import Membership
from apps.orders.models import Customer, OrderItem, SessionParticipant, TableSession
from apps.tables.models import new_token
from apps.tenancy.context import current_restaurant_id
from apps.tenancy.models import BranchModel, TenantModel


def money_field(**options):
    return models.DecimalField(max_digits=12, decimal_places=2, **options)


def rate():
    return models.DecimalField(max_digits=5, decimal_places=2, default=0)


class BillingSettings(TenantModel):
    """How this restaurant's bills are made up. One row, made when first needed.

    Everything starts at zero on purpose: which taxes and charges apply is for the owner to
    decide with an accountant, not for this software to assume.
    """

    tax_name = models.CharField(max_length=30, default="VAT", blank=True)
    tax_rate = rate()
    prices_include_tax = models.BooleanField(default=False)
    service_charge_rate = rate()
    legal_name = models.CharField(max_length=150, blank=True)
    tax_number = models.CharField(max_length=50, blank=True)
    footer = models.CharField(max_length=300, blank=True)
    # Pretend payments for trying things out. Every screen and receipt says so.
    demo_payments = models.BooleanField(default=False)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["restaurant"], name="billing_settings_once"),
            models.CheckConstraint(
                condition=models.Q(tax_rate__range=(0, 100))
                & models.Q(service_charge_rate__range=(0, 100)),
                name="billing_rates_valid",
            ),
        ]

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(restaurant_id=current_restaurant_id())[0]


class Reduction(TenantModel):
    """What discounts and coupons have in common."""

    class Kind(models.TextChoices):
        PERCENT = "percent"
        AMOUNT = "amount"

    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    value = money_field()
    is_archived = models.BooleanField(default=False)

    class Meta(TenantModel.Meta):
        abstract = True


class Discount(Reduction):
    """Something staff may take off a bill, such as a discount for neighbours."""


class Coupon(Reduction):
    """A code guests enter themselves."""

    code = models.CharField(max_length=30)
    minimum = money_field(default=0)
    valid_from = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    usage_limit = models.PositiveIntegerField(null=True, blank=True)

    class Meta(Reduction.Meta):
        abstract = False
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                "restaurant",
                Upper("code"),
                condition=models.Q(is_archived=False),
                name="coupon_code_unique",
            ),
        ]


class Bill(BranchModel):
    """What one party, or a part of it, has to pay.

    The rates are copied when it is made, and the sums are stored, so a bill never changes
    when the settings do. Several people paying one bill are several payments.
    """

    class Status(models.TextChoices):
        OPEN = "open"
        PAID = "paid"
        VOID = "void"

    session = models.ForeignKey(
        TableSession, on_delete=models.PROTECT, related_name="bills", db_constraint=False
    )
    number = models.PositiveIntegerField()  # Counts up per branch, without gaps.
    business_day = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    currency = models.CharField(max_length=3)
    subtotal = money_field(default=0)
    discount = money_field(default=0)
    service_charge = money_field(default=0)
    tax = money_field(default=0)
    total = money_field(default=0)
    service_charge_rate = rate()
    tax_name = models.CharField(max_length=30, blank=True)
    tax_rate = rate()
    prices_include_tax = models.BooleanField(default=False)
    # Opens the digital receipt, without signing in.
    receipt_token = models.CharField(max_length=40, unique=True, default=new_token)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True)
    void_reason = models.CharField(max_length=200, blank=True)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(fields=["branch", "number"], name="bill_number_unique"),
            models.CheckConstraint(
                condition=models.Q(status__in=["open", "paid", "void"]), name="bill_status_valid"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    subtotal__gte=0,
                    discount__gte=0,
                    discount__lte=models.F("subtotal"),
                    service_charge__gte=0,
                    tax__gte=0,
                    total__gte=0,
                ),
                name="bill_sums_valid",
            ),
        ]
        indexes = [models.Index(fields=["branch", "business_day"], name="bill_by_day")]


class BillCounter(BranchModel):
    last_number = models.PositiveIntegerField()

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(fields=["branch"], name="bill_counter_once"),
        ]


class BillLine(BranchModel):
    bill = models.ForeignKey(
        Bill, on_delete=models.CASCADE, related_name="lines", db_constraint=False
    )
    order_item = models.ForeignKey(
        OrderItem, on_delete=models.PROTECT, related_name="bill_lines", db_constraint=False
    )
    quantity = models.PositiveSmallIntegerField()
    amount = money_field()

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(fields=["bill", "order_item"], name="bill_line_once"),
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1, amount__gte=0), name="bill_line_valid"
            ),
        ]


class BillReduction(BranchModel):
    """A discount or coupon on a bill, copied so that it stays what it was."""

    bill = models.ForeignKey(
        Bill, on_delete=models.CASCADE, related_name="reductions", db_constraint=False
    )
    discount = models.ForeignKey(
        Discount, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    coupon = models.ForeignKey(
        Coupon, on_delete=models.PROTECT, related_name="uses", null=True, db_constraint=False
    )
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Reduction.Kind.choices)
    value = money_field()
    amount = money_field(default=0)
    # Set when someone paid a part with loyalty points.
    points = models.PositiveIntegerField(default=0)
    points_of = models.ForeignKey(
        Customer, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    applied_by = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(fields=["bill", "coupon"], name="bill_coupon_once"),
            models.UniqueConstraint(fields=["bill", "discount"], name="bill_discount_once"),
        ]


class Payment(BranchModel):
    """Money for a bill, or an attempt at it. Only `verified` means that it was paid."""

    class Method(models.TextChoices):
        CASH = "cash"
        CARD = "card"  # On the restaurant's own terminal. We never see a card number.
        ONLINE = "online"

    class Status(models.TextChoices):
        CREATED = "created"
        PENDING = "pending"
        VERIFIED = "verified"
        FAILED = "failed"
        EXPIRED = "expired"
        CANCELLED = "cancelled"

    bill = models.ForeignKey(
        Bill, on_delete=models.PROTECT, related_name="payments", db_constraint=False
    )
    method = models.CharField(max_length=10, choices=Method.choices)
    provider = models.CharField(max_length=20, blank=True)
    # No money moved. Kept apart from real money in every sum and on every receipt.
    is_simulated = models.BooleanField(default=False)
    amount = money_field()
    tendered = money_field(null=True)  # The cash handed over, to work out the change.
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CREATED)
    provider_reference = models.CharField(max_length=100, blank=True)
    # Chosen by the browser, so starting the same payment twice gives the same one.
    request_key = models.CharField(max_length=100, blank=True)
    member = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    participant = models.ForeignKey(
        SessionParticipant,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        db_constraint=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True)
    verified_at = models.DateTimeField(null=True)

    OPEN = (Status.CREATED, Status.PENDING)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(amount__gt=0)
                & models.Q(
                    status__in=["created", "pending", "verified", "failed", "expired", "cancelled"]
                ),
                name="payment_valid",
            ),
            models.UniqueConstraint(
                fields=["provider", "provider_reference"],
                condition=~models.Q(provider_reference=""),
                name="payment_reference_unique",
            ),
            models.UniqueConstraint(
                fields=["bill", "request_key"],
                condition=~models.Q(request_key=""),
                name="payment_request_once",
            ),
        ]


class PaymentEvent(BranchModel):
    """Everything that happened to a payment, including what failed."""

    append_only = True

    payment = models.ForeignKey(
        Payment, on_delete=models.PROTECT, related_name="events", db_constraint=False
    )
    type = models.CharField(max_length=30)
    data = models.JSONField(default=dict, encoder=DjangoJSONEncoder)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        related_name="+",
        null=True,
        db_constraint=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)


class Refund(BranchModel):
    """Money given back. A payment itself never stops being verified."""

    append_only = True

    payment = models.ForeignKey(
        Payment, on_delete=models.PROTECT, related_name="refunds", db_constraint=False
    )
    amount = money_field()
    reason = models.CharField(max_length=200)
    approved_by = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", db_constraint=False
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="refund_valid"),
        ]


class SimulatedCharge(models.Model):
    """Plays the part of a payment company's own database. See providers/simulated.py.

    Not a tenant table, because a real company's records would not be in here at all.
    """

    class Status(models.TextChoices):
        WAITING = "waiting"
        PAID = "paid"
        REFUSED = "refused"

    reference = models.CharField(max_length=40, unique=True, default=new_token)
    payee = models.CharField(max_length=150)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.WAITING)
    return_url = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"SIMULATED {self.amount} {self.currency}"


ZERO = Decimal("0.00")
