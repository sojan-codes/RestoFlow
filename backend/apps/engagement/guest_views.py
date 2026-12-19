"""Reservations, reviews, complaints and points, for the customers themselves."""

from datetime import timedelta

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotAuthenticated, NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.resources import list_of, money
from apps.billing.guest_views import GuestBillView
from apps.billing.serializers import GuestBillsSerializer
from apps.billing.services import lock_bill
from apps.core import ratelimit
from apps.core.errors import Conflict, validated
from apps.core.pagination import PageQuerySerializer, newest_first
from apps.orders.models import Customer
from apps.tenancy.context import tenant_context, user_context
from apps.tenancy.models import Branch, Restaurant
from apps.tenancy.public import PublicRestaurantView

from . import services
from .models import Complaint, LoyaltyProgram, Reservation, Review
from .views import PHONE, ReviewSerializer, with_author

HOUR = timedelta(hours=1)


class SignedInView(PublicRestaurantView):
    """For someone with an account, at one restaurant."""

    per_hour = 20

    def count_attempt(self, request):
        if request.method != "GET" and request.user.is_authenticated:
            name = f"engagement.{type(self).__name__}"
            ratelimit.hit(name, str(request.user.pk), limit=self.per_hour, window=HOUR)

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not request.user.is_authenticated:
            raise NotAuthenticated()

    def customer(self):
        return Customer.objects.get_or_create(
            restaurant_id=self.restaurant.id, user=self.request.user
        )[0]


class OwnReservationSerializer(serializers.ModelSerializer):
    restaurant = serializers.CharField(source="restaurant.name")
    slug = serializers.CharField(source="restaurant.slug")
    branch = serializers.CharField(source="branch.name")
    timezone = serializers.CharField(source="branch.timezone")

    class Meta:
        model = Reservation
        fields = [
            "id",
            "restaurant",
            "slug",
            "branch",
            "timezone",
            "party_size",
            "starts_at",
            "status",
            "note",
            "answer",
        ]
        read_only_fields = fields


class ReservationRequestSerializer(serializers.Serializer):
    branch_id = serializers.UUIDField()
    name = serializers.CharField(max_length=100)
    phone = serializers.RegexField(PHONE, max_length=20)
    party_size = serializers.IntegerField(min_value=1, max_value=30)
    starts_at = serializers.DateTimeField()
    note = serializers.CharField(max_length=300, allow_blank=True, default="")


class ReservationRequestView(SignedInView):
    per_hour = 10

    @extend_schema(
        operation_id="guest_reservation",
        request=ReservationRequestSerializer,
        responses={201: OwnReservationSerializer},
    )
    def post(self, request, slug):
        data = dict(validated(ReservationRequestSerializer, request.data))
        branch = Branch.objects.filter(id=data.pop("branch_id"), is_active=True).first()
        if branch is None:
            raise NotFound()
        row = services.request_reservation(branch, customer=self.customer(), **data)
        return Response(OwnReservationSerializer(row).data, status=status.HTTP_201_CREATED)


class ReservationCancelView(SignedInView):
    @extend_schema(operation_id="guest_reservation_cancel", request=None, responses={204: None})
    def post(self, request, slug, reservation_id):
        row = (
            Reservation.objects.select_for_update(of=("self",))
            .filter(id=reservation_id, customer__user=request.user)
            .first()
        )
        if row is None:
            raise NotFound()
        services.move_reservation(row, Reservation.Status.CANCELLED)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReviewInputSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(max_length=1000, allow_blank=True, default="")


class OwnVisitView(SignedInView):
    def visit(self, session_id, **options):
        visit = services.own_visit(self.request.user, session_id, **options)
        if visit is None:
            raise NotFound()
        return visit


class VisitReviewView(OwnVisitView):
    """Write or change one's own review of a visit."""

    @extend_schema(
        operation_id="guest_review", request=ReviewInputSerializer, responses=ReviewSerializer
    )
    def post(self, request, slug, session_id):
        data = validated(ReviewInputSerializer, request.data)
        review = services.save_review(self.visit(session_id), request.user, **data)
        return Response(ReviewSerializer(review).data)


class ComplaintInputSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=2000)


class OwnComplaintSerializer(serializers.ModelSerializer):
    class Meta:
        model = Complaint
        fields = ["id", "body", "status", "resolution", "created_at"]
        read_only_fields = fields


class VisitComplaintView(OwnVisitView):
    per_hour = 5

    @extend_schema(
        operation_id="guest_complaint",
        request=ComplaintInputSerializer,
        responses={201: OwnComplaintSerializer},
    )
    def post(self, request, slug, session_id):
        data = validated(ComplaintInputSerializer, request.data)
        visit = self.visit(session_id, served=False)
        row = services.open_complaint(visit.branch, customer=self.customer(), session=visit, **data)
        return Response(OwnComplaintSerializer(row).data, status=status.HTTP_201_CREATED)


class PublicReviewListView(PublicRestaurantView):
    """Reviews anyone can read. Hidden ones are left out."""

    @extend_schema(
        operation_id="public_reviews",
        parameters=[PageQuerySerializer],
        responses=list_of(ReviewSerializer, paged=True),
    )
    def get(self, request, slug):
        rows = with_author(Review.objects.filter(is_hidden=False))
        page, cursor = newest_first(rows, request)
        return Response({"results": ReviewSerializer(page, many=True).data, "next_cursor": cursor})


class PointsSerializer(serializers.Serializer):
    points = serializers.IntegerField(min_value=1)


class GuestPointsView(GuestBillView):
    """Pay a part of a bill with one's own points."""

    @extend_schema(
        operation_id="guest_points", request=PointsSerializer, responses=GuestBillsSerializer
    )
    def post(self, request, slug, bill_id):
        points = validated(PointsSerializer, request.data)["points"]
        if self.participant.customer_id is None:
            raise Conflict("Sign in before you join the table to use points.", code="no_account")
        bill = lock_bill(bill_id, session_id=self.participant.session_id)
        services.spend(bill, self.participant.customer, points)
        return Response(self.bills())


class OwnReviewSerializer(serializers.ModelSerializer):
    visit_id = serializers.UUIDField(source="session_id")

    class Meta:
        model = Review
        fields = ["id", "visit_id", "rating", "comment", "reply", "is_hidden", "created_at"]
        read_only_fields = fields


class OwnPlaceSerializer(serializers.Serializer):
    """What one person has at one restaurant."""

    restaurant = serializers.CharField()
    slug = serializers.CharField()
    currency = serializers.CharField()
    points = serializers.IntegerField()
    point_value = money(allow_null=True, help_text="Empty without a loyalty program")
    minimum_points = serializers.IntegerField()
    reservations = OwnReservationSerializer(many=True)
    complaints = OwnComplaintSerializer(many=True)
    reviews = OwnReviewSerializer(many=True)


class OwnPlacesView(APIView):
    """Points, reservations, reviews and complaints of the signed-in person, everywhere."""

    @extend_schema(operation_id="own_places", responses=list_of(OwnPlaceSerializer))
    def get(self, request):
        with user_context(request.user.pk):
            places = list(
                Customer._base_manager.filter(user=request.user).values_list(
                    "restaurant_id", flat=True
                )
            )
        results = []
        for restaurant in Restaurant.objects.filter(id__in=places).order_by("name"):
            with tenant_context(restaurant.id):
                me = Customer.objects.get(user=request.user)
                program = LoyaltyProgram.objects.first()
                active = bool(program and program.is_running)
                data = {
                    "restaurant": restaurant.name,
                    "slug": restaurant.slug,
                    "currency": restaurant.currency,
                    "points": services.balance(me),
                    "point_value": program.point_value if active else None,
                    "minimum_points": program.minimum_points if active else 0,
                    "reservations": Reservation.objects.filter(customer=me)
                    .select_related("restaurant", "branch")
                    .order_by("-starts_at")[:20],
                    "complaints": Complaint.objects.filter(customer=me).order_by("-id")[:20],
                    "reviews": Review.objects.filter(customer=me).order_by("-id"),
                }
                results.append(OwnPlaceSerializer(data).data)
        return Response({"results": results})
