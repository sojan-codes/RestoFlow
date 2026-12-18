"""Orders, as staff see and handle them."""

from django.db.models import Prefetch
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.access.api import BranchAPIView
from apps.access.models import Membership
from apps.access.permissions import Permission
from apps.access.resolver import load_access
from apps.access.resources import audit, list_of
from apps.audit.log import Action
from apps.core import live
from apps.core.errors import Conflict, validated
from apps.core.pagination import PageQuerySerializer, newest_first

from . import services
from .idempotency import once
from .models import Order, TableSession, WaiterCall
from .serializers import (
    ItemChangeSerializer,
    OrderInputSerializer,
    OrderPageSerializer,
    OrderSerializer,
    PrioritySerializer,
    ReasonSerializer,
    SessionSerializer,
    TableChoiceSerializer,
    TodaySerializer,
    WaiterCallSerializer,
    WaiterChoiceSerializer,
    WaiterSerializer,
    orders_for_display,
)

P = Permission
IDEMPOTENCY = OpenApiParameter(
    "Idempotency-Key",
    OpenApiTypes.STR,
    OpenApiParameter.HEADER,
    required=True,
    description="A random value. Repeat it when repeating the request.",
)


class DayFilterSerializer(serializers.Serializer):
    day = serializers.DateField(required=False, help_text="A business day")


def order_answer(order, code=status.HTTP_200_OK):
    fresh = orders_for_display(Order.objects.filter(id=order.id)).get()
    return Response(OrderSerializer(fresh).data, status=code)


# --- visits --------------------------------------------------------------------------------


class SessionView(BranchAPIView):
    def sessions(self):
        return (
            TableSession.objects.filter(branch=self.branch)
            .select_related("table", "waiter__user")
            .prefetch_related(
                "participants",
                Prefetch("orders", orders_for_display(Order.objects.order_by("id"))),
            )
        )

    def answer(self, session_id, code=status.HTTP_200_OK):
        session = self.sessions().filter(id=session_id).first()
        if session is None:
            raise NotFound()
        return Response(SessionSerializer(session).data, status=code)


class SessionListView(SessionView):
    """Parties that are here now."""

    required_permissions = {"GET": P.ORDER_VIEW, "POST": P.ORDER_CREATE}

    @extend_schema(operation_id="session_list", responses=list_of(SessionSerializer))
    def get(self, request, restaurant_id, branch_id):
        sessions = self.sessions().filter(closed_at=None).order_by("opened_at")
        # Someone who is still choosing what to pick up is of no interest yet.
        sessions = sessions.exclude(kind=TableSession.Kind.PICKUP, orders=None).distinct()
        return Response({"results": SessionSerializer(sessions, many=True).data})

    @extend_schema(
        operation_id="session_open",
        request=TableChoiceSerializer,
        responses={201: SessionSerializer},
    )
    def post(self, request, restaurant_id, branch_id):
        data = validated(TableChoiceSerializer, request.data)
        table = services.lock_table(data["table_id"], self.branch)
        session = services.open_session(table, waiter=self.access.membership)
        return self.answer(session.id, status.HTTP_201_CREATED)


class SessionDetailView(SessionView):
    required_permissions = {"GET": P.ORDER_VIEW}

    @extend_schema(operation_id="session_detail", responses=SessionSerializer)
    def get(self, request, restaurant_id, branch_id, session_id):
        return self.answer(session_id)


class SessionOrderView(SessionView):
    """Take an order for a table."""

    required_permissions = {"POST": P.ORDER_CREATE}

    @extend_schema(
        operation_id="session_order",
        parameters=[IDEMPOTENCY],
        request=OrderInputSerializer,
        responses={201: OrderSerializer},
    )
    def post(self, request, restaurant_id, branch_id, session_id):
        data = validated(OrderInputSerializer, request.data)

        def run():
            session = services.lock_session(session_id, self.branch)
            order = services.place_for_table(
                session,
                data["items"],
                note=data["note"],
                member=self.access.membership,
                actor=request.user,
            )
            return order_answer(order, status.HTTP_201_CREATED)

        return once(request, self.access.restaurant, f"user:{request.user.pk}", run)


class SessionCloseView(SessionView):
    """The guests have left. If they still owe something, it takes bill.manage and a reason."""

    required_permissions = {"POST": P.ORDER_UPDATE}

    @extend_schema(operation_id="session_close", request=ReasonSerializer, responses={204: None})
    def post(self, request, restaurant_id, branch_id, session_id):
        from apps.billing.services import unpaid

        reason = validated(ReasonSerializer, request.data)["reason"]
        session = services.lock_session(session_id, self.branch)
        services.close_session(session)
        if owed := unpaid(session):
            if not reason or not self.access.has(P.BILL_MANAGE, self.branch.id):
                raise Conflict(f"{owed} has not been paid yet.", code="unpaid")
            audit(self, Action.VISIT_UNPAID, session, amount=str(owed), reason=reason)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionTransferView(SessionView):
    required_permissions = {"POST": P.ORDER_TRANSFER}

    @extend_schema(
        operation_id="session_transfer", request=TableChoiceSerializer, responses=SessionSerializer
    )
    def post(self, request, restaurant_id, branch_id, session_id):
        table_id = validated(TableChoiceSerializer, request.data)["table_id"]
        services.transfer(services.lock_session(session_id, self.branch), table_id)
        return self.answer(session_id)


def waiters_of(branch):
    """Active members who may take orders at the branch."""
    members = (
        Membership.objects.filter(status=Membership.Status.ACTIVE)
        .select_related("user", "restaurant")
        .order_by("user__full_name")
    )
    return [m for m in members if load_access(m).has(P.ORDER_CREATE, branch.id)]


class WaiterListView(BranchAPIView):
    required_permissions = {"GET": P.ORDER_ASSIGN}

    @extend_schema(operation_id="waiter_list", responses=list_of(WaiterSerializer))
    def get(self, request, restaurant_id, branch_id):
        return Response({"results": WaiterSerializer(waiters_of(self.branch), many=True).data})


class SessionWaiterView(SessionView):
    required_permissions = {"POST": P.ORDER_ASSIGN}

    @extend_schema(
        operation_id="session_waiter", request=WaiterChoiceSerializer, responses=SessionSerializer
    )
    def post(self, request, restaurant_id, branch_id, session_id):
        member_id = validated(WaiterChoiceSerializer, request.data)["member_id"]
        session = services.lock_session(session_id, self.branch)
        waiter = None
        if member_id:
            waiter = next((m for m in waiters_of(self.branch) if m.id == member_id), None)
            if waiter is None:
                raise ValidationError({"member_id": ["This person cannot take orders here."]})
        session.waiter = waiter
        session.save()
        live.session_changed(session)
        return self.answer(session_id)


# --- orders --------------------------------------------------------------------------------


class OrderView(BranchAPIView):
    def order(self, order_id):
        return services.lock_order(order_id, branch=self.branch)

    def may_stop_kitchen(self):
        return self.access.has(P.ORDER_CANCEL, self.branch.id)


class OrderListView(OrderView):
    """Every order of the branch, newest first."""

    required_permissions = {"GET": P.ORDER_VIEW}

    @extend_schema(
        operation_id="order_list",
        parameters=[PageQuerySerializer, DayFilterSerializer],
        responses=OrderPageSerializer,
    )
    def get(self, request, restaurant_id, branch_id):
        orders = Order.objects.filter(branch=self.branch)
        if day := validated(DayFilterSerializer, request.query_params).get("day"):
            orders = orders.filter(business_day=day)
        page, cursor = newest_first(orders_for_display(orders), request)
        return Response({"results": OrderSerializer(page, many=True).data, "next_cursor": cursor})


class TodayView(BranchAPIView):
    required_permissions = {"GET": P.ORDER_VIEW}

    @extend_schema(operation_id="today", responses=TodaySerializer)
    def get(self, request, restaurant_id, branch_id):
        return Response(TodaySerializer(services.today(self.branch)).data)


class OrderServeView(OrderView):
    """Everything that is ready was brought to the table."""

    required_permissions = {"POST": P.ORDER_UPDATE}

    @extend_schema(operation_id="order_serve", request=None, responses=OrderSerializer)
    def post(self, request, restaurant_id, branch_id, order_id):
        order = self.order(order_id)
        services.serve(order, request.user)
        return order_answer(order)


class OrderPriorityView(OrderView):
    required_permissions = {"POST": P.ORDER_PRIORITIZE}

    @extend_schema(
        operation_id="order_priority", request=PrioritySerializer, responses=OrderSerializer
    )
    def post(self, request, restaurant_id, branch_id, order_id):
        priority = validated(PrioritySerializer, request.data)["priority"]
        order = self.order(order_id)
        services.set_priority(order, priority, request.user)
        return order_answer(order)


class OrderCancelView(OrderView):
    """Once the kitchen has started, it takes order.cancel and a reason."""

    required_permissions = {"POST": P.ORDER_UPDATE}

    @extend_schema(operation_id="order_cancel", request=ReasonSerializer, responses=OrderSerializer)
    def post(self, request, restaurant_id, branch_id, order_id):
        reason = validated(ReasonSerializer, request.data)["reason"]
        order = self.order(order_id)
        services.cancel_order(
            order, reason=reason, actor=request.user, may_stop_kitchen=self.may_stop_kitchen()
        )
        return order_answer(order)


class OrderItemView(OrderView):
    required_permissions = {"PUT": P.ORDER_UPDATE}

    @extend_schema(
        operation_id="order_item_change", request=ItemChangeSerializer, responses=OrderSerializer
    )
    def put(self, request, restaurant_id, branch_id, item_id):
        data = validated(ItemChangeSerializer, request.data)
        order, item = services.lock_item(item_id, branch=self.branch)
        services.change_item(order, item, **data, actor=request.user)
        return order_answer(order)


class OrderItemCancelView(OrderView):
    required_permissions = {"POST": P.ORDER_UPDATE}

    @extend_schema(
        operation_id="order_item_cancel", request=ReasonSerializer, responses=OrderSerializer
    )
    def post(self, request, restaurant_id, branch_id, item_id):
        reason = validated(ReasonSerializer, request.data)["reason"]
        order, item = services.lock_item(item_id, branch=self.branch)
        services.cancel_item(
            order,
            item,
            reason=reason,
            actor=request.user,
            may_stop_kitchen=self.may_stop_kitchen(),
        )
        return order_answer(order)


class OrderItemServeView(OrderView):
    required_permissions = {"POST": P.ORDER_UPDATE}

    @extend_schema(operation_id="order_item_serve", request=None, responses=OrderSerializer)
    def post(self, request, restaurant_id, branch_id, item_id):
        order, item = services.lock_item(item_id, branch=self.branch)
        services.serve(order, request.user, item)
        return order_answer(order)


# --- kitchen -------------------------------------------------------------------------------


class KitchenView(OrderView):
    """What the kitchen has to do: urgent orders first, then the oldest."""

    required_permissions = {"GET": P.KITCHEN_VIEW}

    @extend_schema(operation_id="kitchen", responses=list_of(OrderSerializer))
    def get(self, request, restaurant_id, branch_id):
        orders = Order.objects.filter(branch=self.branch, status__in=Order.OPEN)
        orders = orders_for_display(orders).order_by("-priority", "id")
        return Response({"results": OrderSerializer(orders, many=True).data})


def kitchen_step(name, run):
    """An endpoint for one step of the kitchen's work on a whole order."""

    class StepView(OrderView):
        required_permissions = {"POST": P.KITCHEN_UPDATE}

        @extend_schema(operation_id=f"kitchen_{name}", request=None, responses=OrderSerializer)
        def post(self, request, restaurant_id, branch_id, order_id):
            order = self.order(order_id)
            run(order, request.user)
            return order_answer(order)

    return StepView


def kitchen_item_step(name, run):
    class ItemStepView(OrderView):
        required_permissions = {"POST": P.KITCHEN_UPDATE}

        @extend_schema(operation_id=f"kitchen_item_{name}", request=None, responses=OrderSerializer)
        def post(self, request, restaurant_id, branch_id, item_id):
            order, item = services.lock_item(item_id, branch=self.branch)
            run(order, request.user, item)
            return order_answer(order)

    return ItemStepView


# --- waiter calls --------------------------------------------------------------------------


class WaiterCallListView(BranchAPIView):
    required_permissions = {"GET": P.ORDER_VIEW}

    @extend_schema(operation_id="waiter_call_list", responses=list_of(WaiterCallSerializer))
    def get(self, request, restaurant_id, branch_id):
        calls = WaiterCall.objects.filter(branch=self.branch, handled_at=None)
        calls = calls.select_related("session__table").order_by("id")
        return Response({"results": WaiterCallSerializer(calls, many=True).data})


class WaiterCallDoneView(BranchAPIView):
    required_permissions = {"POST": P.ORDER_UPDATE}

    @extend_schema(operation_id="waiter_call_done", request=None, responses={204: None})
    def post(self, request, restaurant_id, branch_id, call_id):
        call = (
            WaiterCall.objects.select_for_update(of=("self",))
            .select_related("session")
            .filter(id=call_id, branch=self.branch, handled_at=None)
            .first()
        )
        if call is None:
            raise NotFound()
        services.answer_call(call, self.access.membership)
        return Response(status=status.HTTP_204_NO_CONTENT)
