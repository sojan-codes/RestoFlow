"""Paying from the phone, receipts, and the page of the pretend payment company."""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import ratelimit
from apps.core.errors import Conflict, validated
from apps.orders.guest_views import GuestView, cookie_name
from apps.orders.services import SessionEnded, find_participant, lock_session
from apps.orders.views import IDEMPOTENCY
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch
from apps.tenancy.public import PublicRestaurantView

from . import services
from .models import Bill, BillingSettings, Payment, SimulatedCharge
from .serializers import (
    CodeSerializer,
    GuestBillCreateSerializer,
    GuestBillsSerializer,
    PaymentStartedSerializer,
    PaymentStatusSerializer,
    PayOnlineSerializer,
    ReceiptSerializer,
    SimulatedChargeSerializer,
    SimulatedOutcomeSerializer,
    bills_for_display,
)

HOUR = timedelta(hours=1)


class GuestBillView(GuestView):
    def bills(self):
        session = self.participant.session
        mine = [
            (item, quantity)
            for item, quantity in services.unbilled(session)
            if item.participant_id == self.participant.id
        ]
        data = {
            "bills": bills_for_display(session.bills.exclude(status="void").order_by("id")),
            "unpaid": services.unpaid(session),
            "mine": sum(item.unit_price * quantity for item, quantity in mine),
            "providers": services.offered_providers(),
        }
        return GuestBillsSerializer(data).data


class GuestBillListView(GuestBillView):
    @extend_schema(operation_id="guest_bills", responses=GuestBillsSerializer)
    def get(self, request, slug):
        return Response(self.bills())

    @extend_schema(
        operation_id="guest_bill_create",
        request=GuestBillCreateSerializer,
        responses={201: GuestBillsSerializer},
    )
    def post(self, request, slug):
        scope = validated(GuestBillCreateSerializer, request.data)["scope"]
        session = lock_session(self.participant.session_id)
        picks = None
        if scope == "mine":
            picks = {
                item.id: quantity
                for item, quantity in services.unbilled(session)
                if item.participant_id == self.participant.id
            }
        services.create_bill(session, picks)
        return Response(self.bills(), status=status.HTTP_201_CREATED)


class GuestCouponView(GuestBillView):
    @extend_schema(
        operation_id="guest_coupon", request=CodeSerializer, responses=GuestBillsSerializer
    )
    def post(self, request, slug, bill_id):
        code = validated(CodeSerializer, request.data)["code"]
        bill = services.lock_bill(bill_id, session_id=self.participant.session_id)
        services.apply_coupon(bill, code)
        return Response(self.bills())

    def count_attempt(self, request):
        # So that nobody can find codes by trying.
        ratelimit.hit("coupon", ratelimit.client_address(request), limit=30, window=HOUR)


class OnlinePaymentView(PublicRestaurantView):
    """Base for steps that talk to a payment company, and so manage their own transactions."""

    manages_transactions = True

    def participant_or_error(self):
        token = self.request.COOKIES.get(cookie_name(self.restaurant.id))
        participant = find_participant(token)
        if participant is None:
            raise SessionEnded()
        return participant


class GuestPayView(OnlinePaymentView):
    """Start an online payment. The answer says where to pay, not that anything is paid."""

    @extend_schema(
        operation_id="guest_pay",
        parameters=[IDEMPOTENCY],
        request=PayOnlineSerializer,
        responses={201: PaymentStartedSerializer},
    )
    def post(self, request, slug, bill_id):
        data = validated(PayOnlineSerializer, request.data)
        key = request.headers.get("Idempotency-Key", "")
        if not 8 <= len(key) <= 100:
            raise ValidationError({"Idempotency-Key": ["Send a random key."]})
        with tenant_context(self.restaurant.id):
            payment = services.begin_online(
                self.participant_or_error(),
                bill_id,
                provider_name=data["provider"],
                amount=data["amount"],
                request_key=key,
            )
        pay_url = services.start_online(self.restaurant, payment.id)
        answer = {"payment_id": payment.id, "pay_url": pay_url}
        return Response(PaymentStartedSerializer(answer).data, status=status.HTTP_201_CREATED)


class GuestPaymentView(OnlinePaymentView):
    """What became of a payment. Asks the company itself, whatever the browser claims.

    Works without the visit's cookie, because people often come back in another browser. The
    ID is random, and the answer names nobody.
    """

    def count_attempt(self, request):
        ratelimit.hit("payment.status", ratelimit.client_address(request), limit=600, window=HOUR)

    @extend_schema(operation_id="guest_payment", responses=PaymentStatusSerializer)
    def get(self, request, slug, payment_id):
        services.verify(self.restaurant.id, payment_id)
        with tenant_context(self.restaurant.id):
            payment = Payment.objects.select_related("bill").get(id=payment_id)
            data = {
                "status": payment.status,
                "amount": payment.amount,
                "currency": payment.currency,
                "is_simulated": payment.is_simulated,
                "receipt_token": payment.bill.receipt_token,
            }
        return Response(PaymentStatusSerializer(data).data)


class ReceiptView(PublicRestaurantView):
    """A digital receipt, for whoever has its link."""

    @extend_schema(operation_id="receipt", responses=ReceiptSerializer)
    def get(self, request, slug, token):
        bill = (
            bills_for_display(Bill.objects.filter(receipt_token=token))
            .exclude(status=Bill.Status.VOID)
            .first()
        )
        if bill is None:
            raise NotFound()
        branch = Branch.objects.get(id=bill.branch_id)
        rules = BillingSettings.current()
        data = {
            "restaurant": self.restaurant.name,
            "legal_name": rules.legal_name,
            "tax_number": rules.tax_number,
            "branch": branch.name,
            "address": branch.address,
            "timezone": branch.timezone,
            "footer": rules.footer,
            "bill": bill,
        }
        return Response(ReceiptSerializer(data).data)


class SimulatedPaymentView(APIView):
    """The pretend company's own page. It exists only where pretend payments are allowed."""

    permission_classes = [AllowAny]

    def charge(self, reference, *, lock=False):
        charges = SimulatedCharge.objects.filter(reference=reference)
        charge = (charges.select_for_update() if lock else charges).first()
        if charge is None or not settings.ALLOW_SIMULATED_PAYMENTS:
            raise NotFound()
        return charge

    @extend_schema(operation_id="simulated_payment", responses=SimulatedChargeSerializer)
    def get(self, request, reference):
        return Response(SimulatedChargeSerializer(self.charge(reference)).data)

    @extend_schema(
        operation_id="simulated_payment_decide",
        request=SimulatedOutcomeSerializer,
        responses=SimulatedChargeSerializer,
    )
    def post(self, request, reference):
        outcome = validated(SimulatedOutcomeSerializer, request.data)["outcome"]
        with transaction.atomic():
            charge = self.charge(reference, lock=True)
            if charge.status != SimulatedCharge.Status.WAITING:
                raise Conflict("This was decided already.", code="already_decided")
            charge.status = outcome
            charge.save()
        return Response(SimulatedChargeSerializer(charge).data)
