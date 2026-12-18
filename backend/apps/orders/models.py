from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models

from apps.access.models import Membership
from apps.menu.models import MenuItem
from apps.tables.models import DiningTable
from apps.tenancy.models import BranchModel, TenantModel


class Customer(TenantModel):
    """A guest with an account, as one restaurant knows them.

    Each restaurant has its own row, so restaurants never share customer records. One extra
    read-only policy lets people find their own rows at every restaurant (migration 0002).
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["restaurant", "user"], name="customer_once"),
        ]


class TableSession(BranchModel):
    """One party's visit, from sitting down to leaving, or from ordering to picking up."""

    class Kind(models.TextChoices):
        DINE_IN = "dine_in"
        PICKUP = "pickup"

    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.DINE_IN)
    table = models.ForeignKey(
        DiningTable,
        on_delete=models.PROTECT,
        related_name="sessions",
        null=True,
        db_constraint=False,
    )
    # Only for picking up: whom to call, by name and by phone.
    contact_name = models.CharField(max_length=100, blank=True)
    contact_phone = models.CharField(max_length=30, blank=True)
    waiter = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True)

    @property
    def label(self):
        """What staff call it."""
        return self.table.label if self.table else self.contact_name

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["table"], condition=models.Q(closed_at=None), name="table_one_open_session"
            ),
            models.CheckConstraint(
                condition=models.Q(kind="dine_in", table__isnull=False)
                | models.Q(kind="pickup", table__isnull=True),
                name="session_kind_valid",
            ),
        ]
        indexes = [models.Index(fields=["branch", "-opened_at"], name="session_by_time")]


class SessionParticipant(BranchModel):
    """Someone at the table, known only by the secret in their browser."""

    session = models.ForeignKey(
        TableSession, on_delete=models.CASCADE, related_name="participants", db_constraint=False
    )
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    display_name = models.CharField(max_length=40)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class CartItem(BranchModel):
    """Something chosen but not ordered yet. The whole table sees one shared cart."""

    session = models.ForeignKey(
        TableSession, on_delete=models.CASCADE, related_name="cart", db_constraint=False
    )
    participant = models.ForeignKey(
        SessionParticipant, on_delete=models.CASCADE, related_name="cart", db_constraint=False
    )
    item = models.ForeignKey(
        MenuItem, on_delete=models.CASCADE, related_name="+", db_constraint=False
    )
    options = models.JSONField(default=list)  # IDs. Checked again when ordering.
    quantity = models.PositiveSmallIntegerField(default=1)
    note = models.CharField(max_length=200, blank=True)


class Order(BranchModel):
    """What a table sent to the kitchen at one moment.

    Its status follows from its items, see services.update_status().
    """

    class Status(models.TextChoices):
        PLACED = "placed"
        ACCEPTED = "accepted"
        PREPARING = "preparing"
        READY = "ready"
        SERVED = "served"
        COMPLETED = "completed"
        CANCELLED = "cancelled"

    class Priority(models.IntegerChoices):
        NORMAL = 0
        HIGH = 1

    session = models.ForeignKey(
        TableSession, on_delete=models.PROTECT, related_name="orders", db_constraint=False
    )
    business_day = models.DateField()
    number = models.PositiveIntegerField()  # Starts at 1 each business day.
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLACED)
    priority = models.PositiveSmallIntegerField(choices=Priority.choices, default=Priority.NORMAL)
    version = models.PositiveIntegerField(default=1)  # Goes up with every change.
    note = models.CharField(max_length=300, blank=True)
    # Who sent it: a guest, or a member of staff for them.
    participant = models.ForeignKey(
        SessionParticipant,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        db_constraint=False,
    )
    member = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    placed_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    ready_at = models.DateTimeField(null=True)
    served_at = models.DateTimeField(null=True)

    OPEN = (Status.PLACED, Status.ACCEPTED, Status.PREPARING, Status.READY)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["branch", "business_day", "number"], name="order_number_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "placed",
                        "accepted",
                        "preparing",
                        "ready",
                        "served",
                        "completed",
                        "cancelled",
                    ]
                ),
                name="order_status_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["branch", "placed_at"],
                condition=models.Q(status__in=["placed", "accepted", "preparing", "ready"]),
                name="order_open",
            ),
        ]


class OrderItem(BranchModel):
    """One line of an order. Name and price are copies, so the menu can change later."""

    class Status(models.TextChoices):
        WAITING = "waiting"  # Can still be changed by the guest.
        PREPARING = "preparing"
        READY = "ready"
        SERVED = "served"
        CANCELLED = "cancelled"

    order = models.ForeignKey(
        Order, on_delete=models.CASCADE, related_name="items", db_constraint=False
    )
    item = models.ForeignKey(
        MenuItem, on_delete=models.PROTECT, related_name="+", db_constraint=False
    )
    participant = models.ForeignKey(
        SessionParticipant,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        db_constraint=False,
    )
    name = models.CharField(max_length=150)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)  # Including the options.
    quantity = models.PositiveSmallIntegerField()
    note = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.WAITING)
    cancel_reason = models.CharField(max_length=200, blank=True)

    @property
    def total(self):
        return self.unit_price * self.quantity

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1, unit_price__gte=0), name="order_item_valid"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=["waiting", "preparing", "ready", "served", "cancelled"]
                ),
                name="order_item_status_valid",
            ),
        ]


class OrderItemOption(BranchModel):
    order_item = models.ForeignKey(
        OrderItem, on_delete=models.CASCADE, related_name="options", db_constraint=False
    )
    # Not a foreign key, because choices can be deleted from the menu. Used for recipes.
    option_id = models.UUIDField()
    name = models.CharField(max_length=100)
    price_change = models.DecimalField(max_digits=12, decimal_places=2)


class OrderEvent(BranchModel):
    """What happened to an order."""

    append_only = True

    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="events", db_constraint=False
    )
    type = models.CharField(max_length=30)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        related_name="+",
        null=True,
        db_constraint=False,
    )
    data = models.JSONField(default=dict, encoder=DjangoJSONEncoder)
    created_at = models.DateTimeField(auto_now_add=True)


class OrderCounter(BranchModel):
    business_day = models.DateField()
    last_number = models.PositiveIntegerField()

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(fields=["branch", "business_day"], name="order_counter_once"),
        ]


class WaiterCall(BranchModel):
    class Reason(models.TextChoices):
        WAITER = "waiter"
        BILL = "bill"
        CLEANING = "cleaning"

    session = models.ForeignKey(
        TableSession, on_delete=models.CASCADE, related_name="calls", db_constraint=False
    )
    reason = models.CharField(max_length=20, choices=Reason.choices, default=Reason.WAITER)
    created_at = models.DateTimeField(auto_now_add=True)
    handled_at = models.DateTimeField(null=True)
    handled_by = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["session", "reason"],
                condition=models.Q(handled_at=None),
                name="waiter_call_once",
            ),
        ]


class IdempotencyKey(TenantModel):
    """The answer to a request that must not happen twice. See idempotency.py."""

    caller = models.CharField(max_length=60)
    key = models.CharField(max_length=100)
    request_hash = models.CharField(max_length=64)
    status = models.PositiveSmallIntegerField(null=True)
    response = models.JSONField(null=True, encoder=DjangoJSONEncoder)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["restaurant", "caller", "key"], name="idempotency_key_once"
            ),
        ]
