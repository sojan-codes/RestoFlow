"""Ordering from a phone at the table, without an account.

A guest is known by a random secret in a cookie that scripts cannot read. It works for one
visit to one table, and stops working when the party leaves.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models import Prefetch
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotAuthenticated, NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.resources import list_of
from apps.core import ratelimit
from apps.core.errors import validated
from apps.menu.services import offers
from apps.tables.models import TableQr
from apps.tenancy.context import tenant_context, user_context
from apps.tenancy.models import Branch, Restaurant
from apps.tenancy.public import PublicRestaurantView

from . import services
from .idempotency import once
from .models import Customer, Order, TableSession
from .serializers import (
    CallSerializer,
    CartChangeSerializer,
    GuestSessionSerializer,
    ItemChangeSerializer,
    JoinSerializer,
    LineInputSerializer,
    OwnVisitSerializer,
    PickupSerializer,
    PlaceCartSerializer,
    order_total,
    orders_for_display,
)
from .views import IDEMPOTENCY

HOUR = timedelta(hours=1)
# Everyone on the restaurant's Wi-Fi shares one address, so this must not be low.
JOINS_PER_ADDRESS = 200
JOINS_PER_CODE = 60
ORDERS_PER_SESSION = 60
PICKUPS_PER_PERSON = 10


def cookie_name(restaurant_id):
    """One per restaurant, so visiting another does not end this visit."""
    return f"guest-{restaurant_id.hex}"


class GuestView(PublicRestaurantView):
    """For someone sitting at a table."""

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        token = request.COOKIES.get(cookie_name(self.restaurant.id))
        self.participant = services.find_participant(token)
        if self.participant is None:
            raise services.SessionEnded()

    def answer(self, code=status.HTTP_200_OK):
        return Response(visit(self.participant), status=code)


def visit(participant):
    session = participant.session
    cart = list(session.cart.select_related("item", "participant").order_by("id"))
    orders = list(orders_for_display(Order.objects.filter(session=session)).order_by("-id"))
    data = {
        "kind": session.kind,
        "table": session.label,
        "branch_id": session.branch_id,
        "branch_name": session.branch.name,
        "my_name": participant.display_name,
        "people": [p.display_name for p in session.participants.order_by("id")],
        "cart": cart,
        "orders": orders,
        "total": sum(order_total(order) for order in orders),
        "open_calls": [c.reason for c in session.calls.filter(handled_at=None)],
    }
    context = {
        "participant": participant,
        "offers": {o.item.id: o for o in offers(session.branch)} if cart else {},
    }
    return GuestSessionSerializer(data, context=context).data


class JoinView(PublicRestaurantView):
    """Sit down at the table of a scanned code, alone or with those already there."""

    def count_attempt(self, request):
        ratelimit.hit(
            "join.address", ratelimit.client_address(request), limit=JOINS_PER_ADDRESS, window=HOUR
        )

    @extend_schema(
        operation_id="guest_join", request=JoinSerializer, responses={201: GuestSessionSerializer}
    )
    def post(self, request, slug):
        data = validated(JoinSerializer, request.data)
        code = TableQr.find(data["token"])
        if code is None:
            raise NotFound()
        ratelimit.hit("join.code", str(code.id), limit=JOINS_PER_CODE, window=HOUR)
        _, token = services.join(code, display_name=data["display_name"], user=request.user)
        return welcome(self.restaurant, token)


def welcome(restaurant, token):
    """The answer that gives a browser its secret."""
    participant = services.find_participant(token)
    response = Response(visit(participant), status=status.HTTP_201_CREATED)
    response.set_cookie(
        cookie_name(restaurant.id),
        token,
        max_age=24 * 60 * 60,
        httponly=True,
        samesite="Lax",
        secure=settings.SESSION_COOKIE_SECURE,
    )
    return response


class PickupView(PublicRestaurantView):
    """Begin an order to pick up, from anywhere. Needs an account."""

    def count_attempt(self, request):
        if request.user.is_authenticated:
            ratelimit.hit("pickup", str(request.user.pk), limit=PICKUPS_PER_PERSON, window=HOUR)

    @extend_schema(
        operation_id="guest_pickup",
        request=PickupSerializer,
        responses={201: GuestSessionSerializer},
    )
    def post(self, request, slug):
        if not request.user.is_authenticated:
            raise NotAuthenticated()
        data = validated(PickupSerializer, request.data)
        branch = Branch.objects.filter(id=data["branch_id"], is_active=True).first()
        if branch is None:
            raise NotFound()
        _, token = services.start_pickup(
            branch, user=request.user, name=data["name"], phone=data["phone"]
        )
        return welcome(self.restaurant, token)


class OwnVisitsView(APIView):
    """What the signed-in person ordered, at every restaurant."""

    per_restaurant = 20

    @extend_schema(operation_id="own_visits", responses=list_of(OwnVisitSerializer))
    def get(self, request):
        with user_context(request.user.pk):
            places = list(
                Customer._base_manager.filter(user=request.user).values_list(
                    "restaurant_id", flat=True
                )
            )
        visits = []
        for restaurant in Restaurant.objects.filter(id__in=places):
            with tenant_context(restaurant.id):
                found = (
                    TableSession.objects.filter(participants__customer__user=request.user)
                    .exclude(orders=None)
                    .select_related("branch", "table")
                    .prefetch_related(
                        "bills",
                        Prefetch("orders", orders_for_display(Order.objects.order_by("id"))),
                    )
                    .distinct()
                    .order_by("-opened_at")[: self.per_restaurant]
                )
                for visit_row in found:
                    visit_row.restaurant_row = restaurant
                    visits.append(OwnVisitSerializer(visit_row).data)
        visits.sort(key=lambda entry: entry["opened_at"], reverse=True)
        return Response({"results": visits})


class GuestSessionView(GuestView):
    @extend_schema(operation_id="guest_session", responses=GuestSessionSerializer)
    def get(self, request, slug):
        return self.answer()


class GuestCartView(GuestView):
    @extend_schema(
        operation_id="guest_cart_add",
        request=LineInputSerializer,
        responses={201: GuestSessionSerializer},
    )
    def post(self, request, slug):
        services.add_to_cart(self.participant, validated(LineInputSerializer, request.data))
        return self.answer(status.HTTP_201_CREATED)


class GuestCartItemView(GuestView):
    @extend_schema(
        operation_id="guest_cart_change",
        request=CartChangeSerializer,
        responses=GuestSessionSerializer,
    )
    def put(self, request, slug, cart_item_id):
        data = validated(CartChangeSerializer, request.data)
        services.change_cart_item(self.participant, cart_item_id, **data)
        return self.answer()


class GuestCartItemRemoveView(GuestView):
    @extend_schema(operation_id="guest_cart_remove", request=None, responses=GuestSessionSerializer)
    def post(self, request, slug, cart_item_id):
        services.remove_cart_item(self.participant, cart_item_id)
        return self.answer()


class GuestOrderView(GuestView):
    """Send the table's cart to the kitchen."""

    @extend_schema(
        operation_id="guest_order",
        parameters=[IDEMPOTENCY],
        request=PlaceCartSerializer,
        responses={201: GuestSessionSerializer},
    )
    def post(self, request, slug):
        note = validated(PlaceCartSerializer, request.data)["note"]

        def run():
            ratelimit.hit(
                "guest.order",
                str(self.participant.session_id),
                limit=ORDERS_PER_SESSION,
                window=HOUR,
            )
            services.place_cart(self.participant, note=note)
            return self.answer(status.HTTP_201_CREATED)

        return once(request, self.restaurant, f"guest:{self.participant.id}", run)


class _OwnItemView(GuestView):
    def own_item(self, item_id):
        order, item = services.lock_item(item_id, session_id=self.participant.session_id)
        if item.participant_id != self.participant.id:
            raise NotFound()  # Everyone changes only what they ordered themselves.
        return order, item


class GuestOrderItemView(_OwnItemView):
    @extend_schema(
        operation_id="guest_order_change",
        request=ItemChangeSerializer,
        responses=GuestSessionSerializer,
    )
    def put(self, request, slug, item_id):
        data = validated(ItemChangeSerializer, request.data)
        services.change_item(*self.own_item(item_id), **data)
        return self.answer()


class GuestOrderItemCancelView(_OwnItemView):
    @extend_schema(
        operation_id="guest_order_cancel", request=None, responses=GuestSessionSerializer
    )
    def post(self, request, slug, item_id):
        services.cancel_item(*self.own_item(item_id))
        return self.answer()


class GuestCallView(GuestView):
    @extend_schema(
        operation_id="guest_call", request=CallSerializer, responses=GuestSessionSerializer
    )
    def post(self, request, slug):
        services.call_waiter(self.participant, validated(CallSerializer, request.data)["reason"])
        return self.answer()
