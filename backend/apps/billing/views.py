"""Bills and payments, as staff handle them."""

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.access.api import BranchAPIView, TenantAPIView
from apps.access.permissions import Permission
from apps.access.resources import audit, audit_change, list_of
from apps.audit.log import Action
from apps.core.errors import validated
from apps.core.pagination import PageQuerySerializer, newest_first
from apps.orders.idempotency import once
from apps.orders.models import TableSession
from apps.orders.services import lock_session
from apps.orders.views import IDEMPOTENCY, DayFilterSerializer

from . import services
from .models import Bill, BillingSettings, Discount, Payment
from .serializers import (
    ApplySerializer,
    BillCreateSerializer,
    BillingSettingsSerializer,
    BillPageSerializer,
    BillSerializer,
    DiscountSerializer,
    RecordPaymentSerializer,
    RefundInputSerializer,
    SessionBillsSerializer,
    VoidSerializer,
    bills_for_display,
)

P = Permission


class BillingSettingsView(TenantAPIView):
    required_permissions = {"GET": P.RESTAURANT_SETTINGS, "PUT": P.RESTAURANT_SETTINGS}

    @extend_schema(operation_id="billing_settings", responses=BillingSettingsSerializer)
    def get(self, request, restaurant_id):
        return Response(BillingSettingsSerializer(BillingSettings.current()).data)

    @extend_schema(
        operation_id="billing_settings_change",
        request=BillingSettingsSerializer,
        responses=BillingSettingsSerializer,
    )
    def put(self, request, restaurant_id):
        current = BillingSettings.current()
        before = BillingSettingsSerializer(current).data
        serializer = BillingSettingsSerializer(current, data=request.data)
        serializer.is_valid(raise_exception=True)
        after = BillingSettingsSerializer(serializer.save()).data
        audit_change(self, current, before, after, values=("tax_rate", "service_charge_rate"))
        return Response(after)


class BillView(BranchAPIView):
    def bill(self, bill_id):
        return services.lock_bill(bill_id, branch=self.branch)

    def answer(self, bill_id, code=status.HTTP_200_OK):
        bill = bills_for_display(Bill.objects.filter(id=bill_id, branch=self.branch)).first()
        if bill is None:
            raise NotFound()
        return Response(BillSerializer(bill).data, status=code)


class SessionBillsView(BillView):
    """The bills of one party, and what is on none yet."""

    required_permissions = {"GET": P.BILL_VIEW, "POST": P.BILL_MANAGE}

    @extend_schema(operation_id="session_bills", responses=SessionBillsSerializer)
    def get(self, request, restaurant_id, branch_id, session_id):
        session = TableSession.objects.filter(id=session_id, branch=self.branch).first()
        if session is None:
            raise NotFound()
        data = {
            "bills": bills_for_display(session.bills.order_by("id")),
            "unbilled": [
                {
                    "order_item_id": item.id,
                    "name": item.name,
                    "ordered_by": item.participant.display_name if item.participant else None,
                    "unit_price": item.unit_price,
                    "quantity": quantity,
                }
                for item, quantity in services.unbilled(session)
            ],
            "unpaid": services.unpaid(session),
        }
        return Response(SessionBillsSerializer(data).data)

    @extend_schema(
        operation_id="bill_create", request=BillCreateSerializer, responses={201: BillSerializer}
    )
    def post(self, request, restaurant_id, branch_id, session_id):
        items = validated(BillCreateSerializer, request.data).get("items")
        picks = None if items is None else {i["order_item_id"]: i["quantity"] for i in items}
        bill = services.create_bill(lock_session(session_id, self.branch), picks)
        return self.answer(bill.id, status.HTTP_201_CREATED)


class BillListView(BillView):
    required_permissions = {"GET": P.BILL_VIEW}

    @extend_schema(
        operation_id="bill_list",
        parameters=[PageQuerySerializer, DayFilterSerializer],
        responses=BillPageSerializer,
    )
    def get(self, request, restaurant_id, branch_id):
        bills = Bill.objects.filter(branch=self.branch)
        if day := validated(DayFilterSerializer, request.query_params).get("day"):
            bills = bills.filter(business_day=day)
        page, cursor = newest_first(bills_for_display(bills), request)
        return Response({"results": BillSerializer(page, many=True).data, "next_cursor": cursor})


class BillDetailView(BillView):
    required_permissions = {"GET": P.BILL_VIEW}

    @extend_schema(operation_id="bill_detail", responses=BillSerializer)
    def get(self, request, restaurant_id, branch_id, bill_id):
        return self.answer(bill_id)


class BillVoidView(BillView):
    """Cancel a bill nobody has paid. It keeps its number."""

    required_permissions = {"POST": P.BILL_MANAGE}

    @extend_schema(operation_id="bill_void", request=VoidSerializer, responses=BillSerializer)
    def post(self, request, restaurant_id, branch_id, bill_id):
        reason = validated(VoidSerializer, request.data)["reason"]
        bill = self.bill(bill_id)
        services.void(bill, reason)
        audit(self, Action.BILL_VOIDED, bill, number=str(bill.number), reason=reason)
        return self.answer(bill_id)


class BranchDiscountListView(BranchAPIView):
    """What staff may take off a bill here."""

    required_permissions = {"GET": P.DISCOUNT_APPLY}

    @extend_schema(operation_id="branch_discounts", responses=list_of(DiscountSerializer))
    def get(self, request, restaurant_id, branch_id):
        rows = Discount.objects.filter(is_archived=False).order_by("name")
        return Response({"results": DiscountSerializer(rows, many=True).data})


class BillReductionView(BillView):
    required_permissions = {"POST": P.DISCOUNT_APPLY}

    @extend_schema(operation_id="bill_reduce", request=ApplySerializer, responses=BillSerializer)
    def post(self, request, restaurant_id, branch_id, bill_id):
        data = validated(ApplySerializer, request.data)
        bill = self.bill(bill_id)
        if code := data.get("code"):
            services.apply_coupon(bill, code)
        else:
            discount = Discount.objects.filter(id=data["discount_id"], is_archived=False).first()
            if discount is None:
                raise ValidationError({"discount_id": ["This discount does not exist."]})
            services.apply_discount(bill, discount, self.access.membership)
        return self.answer(bill_id)


class BillReductionRemoveView(BillView):
    required_permissions = {"POST": P.DISCOUNT_APPLY}

    @extend_schema(operation_id="bill_reduction_remove", request=None, responses=BillSerializer)
    def post(self, request, restaurant_id, branch_id, bill_id, reduction_id):
        services.remove_reduction(self.bill(bill_id), reduction_id)
        return self.answer(bill_id)


class BillPaymentView(BillView):
    """Record cash, or a card payment taken on the restaurant's own terminal."""

    required_permissions = {"POST": P.PAYMENT_RECORD}

    @extend_schema(
        operation_id="payment_record",
        parameters=[IDEMPOTENCY],
        request=RecordPaymentSerializer,
        responses={201: BillSerializer},
    )
    def post(self, request, restaurant_id, branch_id, bill_id):
        data = validated(RecordPaymentSerializer, request.data)

        def run():
            services.record_payment(
                self.bill(bill_id), **data, member=self.access.membership, actor=request.user
            )
            return self.answer(bill_id, status.HTTP_201_CREATED)

        return once(request, self.access.restaurant, f"user:{request.user.pk}", run)


class PaymentRefundView(BillView):
    """Note that money was given back. Sending it is up to the restaurant."""

    required_permissions = {"POST": P.REFUND_CREATE}

    @extend_schema(
        operation_id="payment_refund",
        parameters=[IDEMPOTENCY],
        request=RefundInputSerializer,
        responses={201: BillSerializer},
    )
    def post(self, request, restaurant_id, branch_id, payment_id):
        data = validated(RefundInputSerializer, request.data)

        def run():
            found = Payment.objects.filter(id=payment_id, branch=self.branch).first()
            if found is None:
                raise NotFound()
            bill = services.lock_bill(found.bill_id)
            payment = Payment.objects.select_for_update().get(id=payment_id)
            payment.bill = bill
            services.refund(payment, **data, member=self.access.membership, actor=request.user)
            audit(
                self,
                Action.PAYMENT_REFUNDED,
                payment,
                amount=str(data["amount"]),
                method=payment.method,
                reason=data["reason"],
            )
            return self.answer(payment.bill_id, status.HTTP_201_CREATED)

        return once(request, self.access.restaurant, f"user:{request.user.pk}", run)
