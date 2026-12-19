"""Reservations, reviews, complaints and points, for staff."""

from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.access.api import BranchAPIView, TenantAPIView
from apps.access.permissions import Permission
from apps.access.resources import BranchNameSerializer, audit_change, list_of, where_allowed
from apps.core.errors import Conflict, validated
from apps.core.pagination import PageQuerySerializer, newest_first
from apps.discovery.tasks import refresh_listing
from apps.orders.models import Customer, TableSession
from apps.tenancy.models import Plan
from apps.workforce.views import ColleagueField, PeriodSerializer

from . import services
from .models import Complaint, LoyaltyEntry, LoyaltyProgram, Reservation, Review
from .tasks import send_complaint_email

P = Permission
PHONE = r"^[+()\d\s-]{7,20}$"


# --- reservations --------------------------------------------------------------------------


class ReservationSerializer(serializers.ModelSerializer):
    table_id = serializers.UUIDField(allow_null=True)
    table = serializers.SerializerMethodField()

    class Meta:
        model = Reservation
        fields = [
            "id",
            "name",
            "phone",
            "party_size",
            "starts_at",
            "ends_at",
            "status",
            "note",
            "answer",
            "table_id",
            "table",
            "created_at",
        ]
        read_only_fields = fields

    def get_table(self, reservation) -> str | None:
        return reservation.table.label if reservation.table else None


class ReservationInputSerializer(serializers.Serializer):
    """For a guest on the phone, written down by staff. It counts as confirmed."""

    name = serializers.CharField(max_length=100)
    phone = serializers.RegexField(PHONE, max_length=20)
    party_size = serializers.IntegerField(min_value=1, max_value=100)
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField(required=False)
    table_id = serializers.UUIDField(allow_null=True, default=None)
    note = serializers.CharField(max_length=300, allow_blank=True, default="")

    def validate(self, data):
        data.setdefault("ends_at", data["starts_at"] + services.STAY)
        if data["ends_at"] <= data["starts_at"]:
            raise serializers.ValidationError({"ends_at": ["This is before the start."]})
        return data


class ReservationStepSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=["confirmed", "declined", "cancelled", "seated", "no_show"]
    )
    table_id = serializers.UUIDField(required=False, allow_null=True)
    answer = serializers.CharField(max_length=300, allow_blank=True, default="")


class WaitingRequestsSerializer(serializers.Serializer):
    branch = BranchNameSerializer()
    count = serializers.IntegerField()


class ReservationWaitingView(TenantAPIView):
    """At which branches guests wait for an answer. The plan for the day is made at each branch,
    but a request must not go unseen because someone looks at another one."""

    any_branch = True
    required_permissions = {"GET": P.RESERVATION_MANAGE}

    @extend_schema(
        operation_id="reservations_waiting", responses=list_of(WaitingRequestsSerializer)
    )
    def get(self, request, restaurant_id):
        waiting = Reservation.objects.filter(
            status=Reservation.Status.REQUESTED, starts_at__gte=timezone.now()
        )
        rows = (
            where_allowed(waiting, self.access, P.RESERVATION_MANAGE)
            .values("branch_id", "branch__name")
            .annotate(count=Count("id"))
            .order_by("branch__name")
        )
        found = [
            {"branch": {"id": r["branch_id"], "name": r["branch__name"]}, "count": r["count"]}
            for r in rows
        ]
        return Response({"results": WaitingRequestsSerializer(found, many=True).data})


class ReservationListView(BranchAPIView):
    feature = Plan.Feature.RESERVATIONS
    required_permissions = {"GET": P.RESERVATION_MANAGE, "POST": P.RESERVATION_MANAGE}

    @extend_schema(
        operation_id="reservation_list",
        parameters=[PeriodSerializer],
        responses=list_of(ReservationSerializer),
    )
    def get(self, request, restaurant_id, branch_id):
        """From today on, or the days asked for."""
        data = validated(PeriodSerializer, request.query_params)
        rows = Reservation.objects.filter(branch=self.branch).select_related("table")
        first = data.get("first") or self.branch.business_day()
        start, end = self.branch.day_bounds(first, data.get("last"))
        rows = rows.filter(starts_at__gte=start)
        if "first" in data:
            rows = rows.filter(starts_at__lt=end)
        rows = rows.order_by("starts_at")[:300]
        return Response({"results": ReservationSerializer(rows, many=True).data})

    @extend_schema(
        operation_id="reservation_add",
        request=ReservationInputSerializer,
        responses={201: ReservationSerializer},
    )
    def post(self, request, restaurant_id, branch_id):
        data = dict(validated(ReservationInputSerializer, request.data))
        table = services.lock_table(self.branch, data.pop("table_id"))
        if table:
            services.refuse_double_booking(self.branch, table, data["starts_at"], data["ends_at"])
        row = Reservation.objects.create(
            restaurant=self.access.restaurant,
            branch=self.branch,
            table=table,
            status=Reservation.Status.CONFIRMED,
            handled_by=self.access.membership,
            **data,
        )
        return Response(ReservationSerializer(row).data, status=status.HTTP_201_CREATED)


class ReservationStepView(BranchAPIView):
    required_permissions = {"POST": P.RESERVATION_MANAGE}

    @extend_schema(
        operation_id="reservation_step",
        request=ReservationStepSerializer,
        responses=ReservationSerializer,
    )
    def post(self, request, restaurant_id, branch_id, reservation_id):
        data = validated(ReservationStepSerializer, request.data)
        table = services.lock_table(self.branch, data.get("table_id"))
        row = (
            Reservation.objects.select_for_update(of=("self",))
            .select_related("table")
            .filter(id=reservation_id, branch=self.branch)
            .first()
        )
        if row is None:
            raise NotFound()
        if "table_id" in data:
            row.table = table
        if row.table and data["status"] == "confirmed":
            table = services.lock_table(self.branch, row.table_id)
            services.refuse_double_booking(
                self.branch, table, row.starts_at, row.ends_at, except_id=row.id
            )
        services.move_reservation(
            row, data["status"], member=self.access.membership, answer=data["answer"]
        )
        return Response(ReservationSerializer(row).data)


# --- reviews -------------------------------------------------------------------------------


class ReviewSerializer(serializers.ModelSerializer):
    branch = BranchNameSerializer(read_only=True)
    author = serializers.SerializerMethodField(help_text="The first name only")

    class Meta:
        model = Review
        fields = [
            "id",
            "branch",
            "author",
            "rating",
            "comment",
            "reply",
            "replied_at",
            "is_hidden",
            "created_at",
        ]
        read_only_fields = fields

    def get_author(self, review) -> str:
        return (review.customer.user.full_name.split() or ["Guest"])[0]


class ReviewAnswerSerializer(serializers.Serializer):
    reply = serializers.CharField(max_length=1000, allow_blank=True, default="")
    is_hidden = serializers.BooleanField(default=False)


def with_author(reviews):
    return reviews.select_related("branch", "customer__user")


class OneOfThemSerializer(PageQuerySerializer):
    id = serializers.UUIDField(required=False, help_text="Only this one, as a notice links to it")


class ReviewInboxView(TenantAPIView):
    """Of every branch where one may answer, so that none waits behind another branch."""

    any_branch = True
    required_permissions = {"GET": P.REVIEW_MANAGE}

    @extend_schema(
        operation_id="review_inbox",
        parameters=[OneOfThemSerializer],
        responses=list_of(ReviewSerializer, paged=True),
    )
    def get(self, request, restaurant_id):
        query = validated(OneOfThemSerializer, request.query_params)
        rows = where_allowed(with_author(Review.objects), self.access, P.REVIEW_MANAGE)
        if "id" in query:
            rows = rows.filter(id=query["id"])
        page, cursor = newest_first(rows, request)
        return Response({"results": ReviewSerializer(page, many=True).data, "next_cursor": cursor})


class ReviewListView(BranchAPIView):
    required_permissions = {"GET": P.REVIEW_MANAGE}

    @extend_schema(
        operation_id="review_list",
        parameters=[PageQuerySerializer],
        responses=list_of(ReviewSerializer, paged=True),
    )
    def get(self, request, restaurant_id, branch_id):
        rows = with_author(Review.objects.filter(branch=self.branch))
        page, cursor = newest_first(rows, request)
        return Response({"results": ReviewSerializer(page, many=True).data, "next_cursor": cursor})


class ReviewAnswerView(BranchAPIView):
    """Reply, or hide something abusive. Hiding is in the audit log, and the rating stays."""

    required_permissions = {"POST": P.REVIEW_MANAGE}

    @extend_schema(
        operation_id="review_answer", request=ReviewAnswerSerializer, responses=ReviewSerializer
    )
    def post(self, request, restaurant_id, branch_id, review_id):
        data = validated(ReviewAnswerSerializer, request.data)
        row = Review.objects.select_for_update().filter(id=review_id, branch=self.branch).first()
        if row is None:
            raise NotFound()
        before = {"is_hidden": row.is_hidden}
        if data["reply"] != row.reply:
            row.reply, row.replied_at = data["reply"], timezone.now() if data["reply"] else None
        row.is_hidden = data["is_hidden"]
        row.save()
        audit_change(self, row, before, {"is_hidden": row.is_hidden}, values=("is_hidden",))
        refresh_listing.enqueue(restaurant_id=str(restaurant_id))
        return Response(ReviewSerializer(row).data)


# --- complaints ----------------------------------------------------------------------------


class ComplaintVisitSerializer(serializers.ModelSerializer):
    """What it is about, so that nobody has to ask the guest."""

    place = serializers.CharField(source="label", help_text="Table, or who picked up")
    orders = serializers.SerializerMethodField(help_text="Their numbers")

    class Meta:
        model = TableSession
        fields = ["id", "kind", "place", "opened_at", "orders"]
        read_only_fields = fields

    def get_orders(self, session) -> list[int]:
        return sorted(order.number for order in session.orders.all())


class ComplaintSerializer(serializers.ModelSerializer):
    branch = BranchNameSerializer(read_only=True)
    visit = ComplaintVisitSerializer(source="session", read_only=True, allow_null=True)
    person = serializers.SerializerMethodField()
    contact = serializers.SerializerMethodField(help_text="Email of a customer with an account")
    assigned_to = serializers.SerializerMethodField()
    assigned_to_id = serializers.UUIDField(allow_null=True)

    class Meta:
        model = Complaint
        fields = [
            "id",
            "branch",
            "visit",
            "person",
            "contact",
            "body",
            "status",
            "assigned_to_id",
            "assigned_to",
            "resolution",
            "created_at",
            "resolved_at",
        ]
        read_only_fields = fields

    def get_person(self, complaint) -> str:
        return complaint.customer.user.full_name if complaint.customer else complaint.name

    def get_contact(self, complaint) -> str | None:
        return complaint.customer.user.email if complaint.customer else None

    def get_assigned_to(self, complaint) -> str | None:
        return complaint.assigned_to.user.full_name if complaint.assigned_to else None


class ComplaintAddSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, allow_blank=True, default="")
    body = serializers.CharField(max_length=2000)


class ComplaintChangeSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Complaint.Status.choices)
    assigned_to_id = ColleagueField(allow_null=True, default=None)
    resolution = serializers.CharField(max_length=2000, allow_blank=True, default="")

    def validate(self, data):
        if data["status"] == Complaint.Status.RESOLVED and not data["resolution"]:
            raise serializers.ValidationError({"resolution": ["Say how it was resolved."]})
        return data


def with_visit(complaints):
    return complaints.select_related(
        "branch", "customer__user", "assigned_to__user", "session__table"
    ).prefetch_related("session__orders")


class ComplaintQuerySerializer(OneOfThemSerializer):
    resolved = serializers.BooleanField(required=False, allow_null=True, default=None)


class ComplaintInboxView(TenantAPIView):
    """Of every branch where one may handle them."""

    any_branch = True
    required_permissions = {"GET": P.COMPLAINT_MANAGE}

    @extend_schema(
        operation_id="complaint_inbox",
        parameters=[ComplaintQuerySerializer],
        responses=list_of(ComplaintSerializer, paged=True),
    )
    def get(self, request, restaurant_id):
        query = validated(ComplaintQuerySerializer, request.query_params)
        rows = where_allowed(with_visit(Complaint.objects), self.access, P.COMPLAINT_MANAGE)
        if "id" in query:
            rows = rows.filter(id=query["id"])
        if query["resolved"] is not None:
            done = Q(status=Complaint.Status.RESOLVED)
            rows = rows.filter(done if query["resolved"] else ~done)
        page, cursor = newest_first(rows, request)
        results = ComplaintSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})


class ComplaintView(BranchAPIView):
    def rows(self):
        return with_visit(Complaint.objects.filter(branch=self.branch))


class ComplaintListView(ComplaintView):
    required_permissions = {"GET": P.COMPLAINT_MANAGE, "POST": P.COMPLAINT_MANAGE}

    @extend_schema(
        operation_id="complaint_list",
        parameters=[PageQuerySerializer],
        responses=list_of(ComplaintSerializer, paged=True),
    )
    def get(self, request, restaurant_id, branch_id):
        page, cursor = newest_first(self.rows(), request)
        results = ComplaintSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})

    @extend_schema(
        operation_id="complaint_add",
        request=ComplaintAddSerializer,
        responses={201: ComplaintSerializer},
    )
    def post(self, request, restaurant_id, branch_id):
        data = validated(ComplaintAddSerializer, request.data)
        row = services.open_complaint(self.branch, **data)
        return Response(ComplaintSerializer(row).data, status=status.HTTP_201_CREATED)


class ComplaintDetailView(ComplaintView):
    required_permissions = {"PUT": P.COMPLAINT_MANAGE}

    @extend_schema(
        operation_id="complaint_change",
        request=ComplaintChangeSerializer,
        responses=ComplaintSerializer,
    )
    def put(self, request, restaurant_id, branch_id, complaint_id):
        serializer = ComplaintChangeSerializer(data=request.data, context={"view": self})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        row = self.rows().select_for_update(of=("self",)).filter(id=complaint_id).first()
        if row is None:
            raise NotFound()
        resolved = data["status"] == Complaint.Status.RESOLVED
        before = (row.status, row.resolution)
        row.status, row.resolution = data["status"], data["resolution"]
        row.assigned_to = data["assigned_to_id"]
        row.resolved_at = (row.resolved_at or timezone.now()) if resolved else None
        row.save()
        if row.customer_id and row.resolution and before != (row.status, row.resolution):
            send_complaint_email.enqueue(restaurant_id=str(restaurant_id), complaint_id=str(row.id))
        return Response(ComplaintSerializer(row).data)


# --- points --------------------------------------------------------------------------------


class LoyaltyProgramSerializer(serializers.ModelSerializer):
    points_per_100 = serializers.IntegerField(min_value=1, max_value=1000)
    point_value = serializers.DecimalField(
        max_digits=8, decimal_places=2, min_value=Decimal("0.01")
    )
    minimum_points = serializers.IntegerField(min_value=1, max_value=1_000_000)

    class Meta:
        model = LoyaltyProgram
        fields = ["is_active", "points_per_100", "point_value", "minimum_points"]


class LoyaltyMemberSerializer(serializers.Serializer):
    customer_id = serializers.UUIDField()
    name = serializers.CharField()
    points = serializers.IntegerField()


class LoyaltySerializer(serializers.Serializer):
    program = LoyaltyProgramSerializer()
    members = LoyaltyMemberSerializer(many=True)


class PointsAdjustSerializer(serializers.Serializer):
    points = serializers.IntegerField(min_value=-100_000, max_value=100_000)
    note = serializers.CharField(max_length=200)


class LoyaltyBaseView(TenantAPIView):
    feature = Plan.Feature.LOYALTY

    def answer(self):
        totals = (
            LoyaltyEntry.objects.values("customer_id", "customer__user__full_name")
            .annotate(total=Sum("points"))
            .order_by("-total")[:200]
        )
        data = {
            "program": LoyaltyProgram.current(),
            "members": [
                {
                    "customer_id": row["customer_id"],
                    "name": row["customer__user__full_name"],
                    "points": row["total"],
                }
                for row in totals
            ],
        }
        return Response(LoyaltySerializer(data).data)


class LoyaltyView(LoyaltyBaseView):
    required_permissions = {"GET": P.LOYALTY_MANAGE, "PUT": P.LOYALTY_MANAGE}

    @extend_schema(operation_id="loyalty", responses=LoyaltySerializer)
    def get(self, request, restaurant_id):
        return self.answer()

    @extend_schema(
        operation_id="loyalty_change",
        request=LoyaltyProgramSerializer,
        responses=LoyaltySerializer,
    )
    def put(self, request, restaurant_id):
        program = LoyaltyProgram.current()
        before = LoyaltyProgramSerializer(program).data
        serializer = LoyaltyProgramSerializer(program, data=request.data)
        serializer.is_valid(raise_exception=True)
        after = LoyaltyProgramSerializer(serializer.save()).data
        audit_change(self, program, before, after, values=tuple(after))
        return self.answer()


class PointsAdjustView(LoyaltyBaseView):
    """Give or take points by hand, with a reason."""

    required_permissions = {"POST": P.LOYALTY_MANAGE}

    @extend_schema(
        operation_id="loyalty_adjust", request=PointsAdjustSerializer, responses=LoyaltySerializer
    )
    def post(self, request, restaurant_id, customer_id):
        data = validated(PointsAdjustSerializer, request.data)
        customer = Customer.objects.select_for_update().filter(id=customer_id).first()
        if customer is None:
            raise NotFound()
        if services.balance(customer) + data["points"] < 0:
            raise Conflict("They do not have that many points.", code="not_enough")
        entry = LoyaltyEntry.objects.create(
            restaurant=self.access.restaurant,
            customer=customer,
            reason=LoyaltyEntry.Reason.ADJUSTED,
            **data,
        )
        audit_change(self, entry, {}, {"points": str(data["points"])}, values=("points",))
        return self.answer()
