from decimal import Decimal

from django.db.models import Prefetch
from rest_framework import serializers

from apps.access.resources import money

from .models import (
    ZERO,
    Bill,
    BillingSettings,
    BillLine,
    BillReduction,
    Coupon,
    Discount,
    Payment,
    Reduction,
    SimulatedCharge,
)

PERCENT = {"max_digits": 5, "decimal_places": 2, "min_value": 0, "max_value": 100}


class BillingSettingsSerializer(serializers.ModelSerializer):
    tax_rate = serializers.DecimalField(**PERCENT)
    service_charge_rate = serializers.DecimalField(**PERCENT)

    class Meta:
        model = BillingSettings
        fields = [
            "tax_name",
            "tax_rate",
            "prices_include_tax",
            "service_charge_rate",
            "legal_name",
            "tax_number",
            "footer",
            "demo_payments",
        ]


class _ReductionSerializer(serializers.ModelSerializer):
    value = money(min_value=Decimal("0.01"))

    def validate(self, data):
        if data["kind"] == Reduction.Kind.PERCENT and data["value"] > 100:
            raise serializers.ValidationError({"value": ["At most 100 percent."]})
        return data


class DiscountSerializer(_ReductionSerializer):
    class Meta:
        model = Discount
        fields = ["id", "name", "kind", "value"]
        read_only_fields = ["id"]


class CouponSerializer(_ReductionSerializer):
    code = serializers.RegexField(r"^[A-Za-z0-9-]{3,30}$")
    minimum = money(default=ZERO)
    used = serializers.SerializerMethodField()

    class Meta:
        model = Coupon
        fields = [
            "id",
            "code",
            "name",
            "kind",
            "value",
            "minimum",
            "valid_from",
            "valid_until",
            "usage_limit",
            "used",
        ]
        read_only_fields = ["id"]

    def get_used(self, coupon) -> int:
        return coupon.uses.exclude(bill__status=Bill.Status.VOID).count()

    def validate_code(self, code):
        return code.upper()


class BillLineSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="order_item.name")
    options = serializers.SerializerMethodField()
    ordered_by = serializers.SerializerMethodField()
    unit_price = money(source="order_item.unit_price")

    class Meta:
        model = BillLine
        fields = ["id", "name", "options", "ordered_by", "unit_price", "quantity", "amount"]
        read_only_fields = fields

    def get_options(self, line) -> list[str]:
        return [option.name for option in line.order_item.options.all()]

    def get_ordered_by(self, line) -> str | None:
        person = line.order_item.participant
        return person.display_name if person else None


class BillReductionSerializer(serializers.ModelSerializer):
    class Meta:
        model = BillReduction
        fields = ["id", "name", "kind", "value", "amount", "points"]
        read_only_fields = fields


class PaymentSerializer(serializers.ModelSerializer):
    refunded = serializers.SerializerMethodField()
    paid_by = serializers.SerializerMethodField(help_text="The guest, if they paid online")

    class Meta:
        model = Payment
        fields = [
            "id",
            "method",
            "is_simulated",
            "amount",
            "tendered",
            "status",
            "refunded",
            "paid_by",
            "created_at",
            "verified_at",
        ]
        read_only_fields = fields

    def get_refunded(self, payment) -> serializers.DecimalField(max_digits=12, decimal_places=2):
        return str(sum((r.amount for r in payment.refunds.all()), ZERO))

    def get_paid_by(self, payment) -> str | None:
        return payment.participant.display_name if payment.participant else None


class BillSerializer(serializers.ModelSerializer):
    session_id = serializers.UUIDField()
    table = serializers.CharField(source="session.label")
    lines = BillLineSerializer(many=True)
    reductions = BillReductionSerializer(many=True)
    payments = serializers.SerializerMethodField()
    paid = serializers.SerializerMethodField()
    outstanding = serializers.SerializerMethodField(help_text="Below zero if too much was paid")
    is_simulated = serializers.SerializerMethodField(
        help_text="Whether any of it was paid with pretend money"
    )

    class Meta:
        model = Bill
        fields = [
            "id",
            "number",
            "session_id",
            "table",
            "status",
            "business_day",
            "currency",
            "subtotal",
            "discount",
            "service_charge",
            "service_charge_rate",
            "tax_name",
            "tax_rate",
            "prices_include_tax",
            "tax",
            "total",
            "paid",
            "outstanding",
            "is_simulated",
            "lines",
            "reductions",
            "payments",
            "receipt_token",
            "created_at",
            "paid_at",
            "void_reason",
        ]
        read_only_fields = fields

    def _verified(self, bill):
        return [p for p in bill.payments.all() if p.status == Payment.Status.VERIFIED]

    def get_payments(self, bill) -> PaymentSerializer(many=True):
        # An attempt that never started is nobody's business.
        shown = [p for p in bill.payments.all() if p.status != Payment.Status.CREATED]
        return PaymentSerializer(shown, many=True).data

    def get_paid(self, bill) -> serializers.DecimalField(max_digits=12, decimal_places=2):
        return str(sum((p.amount for p in self._verified(bill)), ZERO))

    def get_outstanding(self, bill) -> serializers.DecimalField(max_digits=12, decimal_places=2):
        if bill.status == Bill.Status.VOID:
            return "0.00"
        return str(bill.total - sum((p.amount for p in self._verified(bill)), ZERO))

    def get_is_simulated(self, bill) -> bool:
        return any(p.is_simulated for p in self._verified(bill))


def bills_for_display(bills):
    return bills.select_related("session__table").prefetch_related(
        "lines__order_item__options",
        "lines__order_item__participant",
        Prefetch("reductions", BillReduction.objects.order_by("id")),
        Prefetch("payments", Payment.objects.select_related("participant").order_by("id")),
        "payments__refunds",
    )


class BillPageSerializer(serializers.Serializer):
    results = BillSerializer(many=True)
    next_cursor = serializers.UUIDField(allow_null=True)


class UnbilledItemSerializer(serializers.Serializer):
    order_item_id = serializers.UUIDField()
    name = serializers.CharField()
    ordered_by = serializers.CharField(allow_null=True)
    unit_price = money()
    quantity = serializers.IntegerField()


class SessionBillsSerializer(serializers.Serializer):
    bills = BillSerializer(many=True)
    unbilled = UnbilledItemSerializer(many=True)
    unpaid = money(help_text="Everything the party still owes, on bills or not")


class PickSerializer(serializers.Serializer):
    order_item_id = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1, max_value=50)


class BillCreateSerializer(serializers.Serializer):
    items = PickSerializer(
        many=True, required=False, max_length=200, help_text="Leave out for all that is left"
    )


class VoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200)


class ApplySerializer(serializers.Serializer):
    """One of the two."""

    discount_id = serializers.UUIDField(required=False)
    code = serializers.CharField(max_length=30, required=False)

    def validate(self, data):
        if len(data) != 1:
            raise serializers.ValidationError("Send either a discount or a code.")
        return data


class RecordPaymentSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=["cash", "card"])
    amount = money(min_value=Decimal("0.01"))
    tendered = money(required=False, allow_null=True, default=None)


class RefundInputSerializer(serializers.Serializer):
    amount = money(min_value=Decimal("0.01"))
    reason = serializers.CharField(max_length=200)


# --- for guests ----------------------------------------------------------------------------


class GuestBillCreateSerializer(serializers.Serializer):
    scope = serializers.ChoiceField(choices=["all", "mine"])


class CodeSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=30)


class PayOnlineSerializer(serializers.Serializer):
    provider = serializers.CharField(max_length=20)
    amount = money(
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
        default=None,
        help_text="Leave out to pay all that is left",
    )


class PaymentStartedSerializer(serializers.Serializer):
    payment_id = serializers.UUIDField()
    pay_url = serializers.CharField()


class PaymentStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Payment.Status.choices)
    amount = money()
    currency = serializers.CharField()
    is_simulated = serializers.BooleanField()
    receipt_token = serializers.CharField()


class ProviderSerializer(serializers.Serializer):
    name = serializers.CharField()
    label = serializers.CharField()
    is_simulated = serializers.BooleanField()


class GuestBillsSerializer(serializers.Serializer):
    bills = BillSerializer(many=True)
    unpaid = money()
    mine = money(help_text="What the guest who asks ordered, and is on no bill yet")
    providers = ProviderSerializer(many=True)


class ReceiptSerializer(serializers.Serializer):
    restaurant = serializers.CharField()
    legal_name = serializers.CharField()
    tax_number = serializers.CharField()
    branch = serializers.CharField()
    address = serializers.CharField()
    timezone = serializers.CharField()
    footer = serializers.CharField()
    bill = BillSerializer()


class SimulatedChargeSerializer(serializers.ModelSerializer):
    class Meta:
        model = SimulatedCharge
        fields = ["payee", "amount", "currency", "status", "return_url"]
        read_only_fields = fields


class SimulatedOutcomeSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=["paid", "refused"])
