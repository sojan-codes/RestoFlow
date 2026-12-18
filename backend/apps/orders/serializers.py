from decimal import Decimal

from rest_framework import serializers

from apps.access.resources import money

from .models import CartItem, Order, OrderItem, OrderItemOption, TableSession, WaiterCall


class LineInputSerializer(serializers.Serializer):
    """A dish someone wants. There is no price here on purpose: the server decides it."""

    item_id = serializers.UUIDField()
    options = serializers.ListField(
        child=serializers.UUIDField(), default=list, max_length=100, help_text="IDs of choices"
    )
    quantity = serializers.IntegerField(min_value=1, max_value=50, default=1)
    note = serializers.CharField(max_length=200, allow_blank=True, default="")


class OrderInputSerializer(serializers.Serializer):
    items = LineInputSerializer(many=True, allow_empty=False, max_length=100)
    note = serializers.CharField(max_length=300, allow_blank=True, default="")


class PlaceCartSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=300, allow_blank=True, default="")


class CartChangeSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, max_value=50)
    note = serializers.CharField(max_length=200, allow_blank=True, default="")


class ItemChangeSerializer(CartChangeSerializer):
    version = serializers.IntegerField(help_text="Of the order this change is based on")


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200, allow_blank=True, default="")


class PrioritySerializer(serializers.Serializer):
    priority = serializers.ChoiceField(choices=Order.Priority.choices)


class TableChoiceSerializer(serializers.Serializer):
    table_id = serializers.UUIDField()


class WaiterChoiceSerializer(serializers.Serializer):
    member_id = serializers.UUIDField(allow_null=True)


class OrderItemOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItemOption
        fields = ["name", "price_change"]
        read_only_fields = fields


class OrderItemSerializer(serializers.ModelSerializer):
    options = OrderItemOptionSerializer(many=True)
    total = money()
    ordered_by = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField(help_text="Whether the guest who asks ordered it")

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "name",
            "unit_price",
            "quantity",
            "total",
            "note",
            "status",
            "cancel_reason",
            "options",
            "ordered_by",
            "is_mine",
        ]
        read_only_fields = fields

    def get_ordered_by(self, item) -> str | None:
        return item.participant.display_name if item.participant else None

    def get_is_mine(self, item) -> bool:
        me = self.context.get("participant")
        return bool(me and item.participant_id == me.id)


class OrderSerializer(serializers.ModelSerializer):
    session_id = serializers.UUIDField()
    kind = serializers.ChoiceField(source="session.kind", choices=TableSession.Kind.choices)
    table = serializers.CharField(source="session.label", help_text="Or the name for a pickup")
    waiter = serializers.SerializerMethodField()
    items = OrderItemSerializer(many=True)
    total = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            "id",
            "number",
            "session_id",
            "kind",
            "table",
            "waiter",
            "status",
            "priority",
            "version",
            "note",
            "placed_at",
            "started_at",
            "ready_at",
            "served_at",
            "items",
            "total",
        ]
        read_only_fields = fields

    def get_waiter(self, order) -> str | None:
        waiter = order.session.waiter
        return waiter.user.full_name if waiter else None

    def get_total(self, order) -> serializers.DecimalField(max_digits=12, decimal_places=2):
        return str(order_total(order))


def order_total(order):
    total = sum((i.total for i in order.items.all() if i.status != "cancelled"), Decimal(0))
    return total.quantize(Decimal("0.01"))


def orders_for_display(orders):
    return orders.select_related("session__table", "session__waiter__user").prefetch_related(
        "items__options", "items__participant"
    )


class HourSerializer(serializers.Serializer):
    hour = serializers.IntegerField(help_text="In the branch's own time")
    orders = serializers.IntegerField()


class SoldDishSerializer(serializers.Serializer):
    name = serializers.CharField()
    quantity = serializers.IntegerField()


class TodaySerializer(serializers.Serializer):
    """How the current business day is going."""

    business_day = serializers.DateField()
    orders = serializers.IntegerField()
    orders_last_week = serializers.IntegerField(
        help_text="The same weekday a week ago, up to the same time"
    )
    ordered_value = money(help_text="Of what was ordered, not what was paid")
    open_orders = serializers.IntegerField()
    visits = serializers.IntegerField()
    minutes_to_ready = serializers.IntegerField(allow_null=True, help_text="Median")
    tables = serializers.IntegerField()
    tables_taken = serializers.IntegerField()
    hours = HourSerializer(many=True)
    dishes = SoldDishSerializer(many=True)


class OrderPageSerializer(serializers.Serializer):
    results = OrderSerializer(many=True)
    next_cursor = serializers.UUIDField(allow_null=True)


class WaiterCallSerializer(serializers.ModelSerializer):
    table = serializers.CharField(source="session.label")
    session_id = serializers.UUIDField()

    class Meta:
        model = WaiterCall
        fields = ["id", "session_id", "table", "reason", "created_at"]
        read_only_fields = fields


class WaiterSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    full_name = serializers.CharField(source="user.full_name")


class SessionSerializer(serializers.Serializer):
    """A visit as staff see it. With its orders."""

    id = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=TableSession.Kind.choices)
    table_id = serializers.UUIDField(allow_null=True)
    table = serializers.CharField(source="label", help_text="Or the name for a pickup")
    contact_phone = serializers.CharField()
    waiter = WaiterSerializer(allow_null=True)
    opened_at = serializers.DateTimeField()
    closed_at = serializers.DateTimeField(allow_null=True)
    guests = serializers.SerializerMethodField()
    orders = OrderSerializer(many=True)
    total = serializers.SerializerMethodField()

    def get_guests(self, session) -> list[str]:
        return [p.display_name for p in session.participants.all()]

    def get_total(self, session) -> serializers.DecimalField(max_digits=12, decimal_places=2):
        total = sum((order_total(o) for o in session.orders.all()), Decimal("0.00"))
        return str(total)


# --- for guests ----------------------------------------------------------------------------


class JoinSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=40, help_text="From the QR code")
    display_name = serializers.CharField(max_length=40)


class PickupSerializer(serializers.Serializer):
    branch_id = serializers.UUIDField()
    name = serializers.CharField(max_length=100)
    phone = serializers.RegexField(r"^[+()\d\s-]{7,20}$", max_length=20)


class OwnVisitSerializer(serializers.Serializer):
    """A past or present visit, for the person whose account it was."""

    id = serializers.UUIDField()
    restaurant = serializers.CharField(source="restaurant_row.name")
    slug = serializers.CharField(source="restaurant_row.slug")
    currency = serializers.CharField(source="restaurant_row.currency")
    branch = serializers.CharField(source="branch.name")
    kind = serializers.ChoiceField(choices=TableSession.Kind.choices)
    opened_at = serializers.DateTimeField()
    is_open = serializers.SerializerMethodField()
    orders = OrderSerializer(many=True)
    total = serializers.SerializerMethodField()
    receipts = serializers.SerializerMethodField(help_text="Tokens of the digital receipts")

    def get_receipts(self, visit) -> list[str]:
        return [bill.receipt_token for bill in visit.bills.all() if bill.status == "paid"]

    def get_is_open(self, visit) -> bool:
        return visit.closed_at is None

    def get_total(self, visit) -> serializers.DecimalField(max_digits=12, decimal_places=2):
        return str(sum((order_total(o) for o in visit.orders.all()), Decimal("0.00")))


class CartItemSerializer(serializers.ModelSerializer):
    item_id = serializers.UUIDField()
    name = serializers.CharField(source="item.name")
    options = serializers.SerializerMethodField()
    unit_price = serializers.SerializerMethodField()
    is_available = serializers.SerializerMethodField()
    added_by = serializers.CharField(source="participant.display_name")
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = [
            "id",
            "item_id",
            "name",
            "options",
            "unit_price",
            "is_available",
            "quantity",
            "note",
            "added_by",
            "is_mine",
        ]
        read_only_fields = fields

    def _chosen(self, row):
        offer = self.context["offers"].get(row.item_id)
        if offer is None:
            return None, []
        known = {
            str(option.id): option
            for group in offer.item.option_groups.all()
            for option in group.options.all()
        }
        return offer, [known[i] for i in row.options if i in known]

    def get_options(self, row) -> list[str]:
        return [option.name for option in self._chosen(row)[1]]

    def get_unit_price(self, row) -> serializers.DecimalField(
        max_digits=12, decimal_places=2, allow_null=True
    ):
        offer, options = self._chosen(row)
        if offer is None:
            return None
        return str(max(offer.price + sum(o.price_change for o in options), Decimal(0)))

    def get_is_available(self, row) -> bool:
        offer, options = self._chosen(row)
        return bool(offer and offer.is_available and len(options) == len(row.options))

    def get_is_mine(self, row) -> bool:
        return row.participant_id == self.context["participant"].id


class GuestSessionSerializer(serializers.Serializer):
    """The visit as the guests at the table see it."""

    kind = serializers.ChoiceField(choices=TableSession.Kind.choices)
    table = serializers.CharField()
    branch_id = serializers.UUIDField()
    branch_name = serializers.CharField()
    my_name = serializers.CharField()
    people = serializers.ListField(child=serializers.CharField())
    cart = CartItemSerializer(many=True)
    orders = OrderSerializer(many=True)
    total = money(help_text="Of everything ordered so far")
    open_calls = serializers.ListField(
        child=serializers.ChoiceField(choices=WaiterCall.Reason.choices)
    )


class CallSerializer(serializers.Serializer):
    reason = serializers.ChoiceField(choices=WaiterCall.Reason.choices, default="waiter")
