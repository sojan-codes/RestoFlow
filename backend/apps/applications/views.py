from datetime import timedelta

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import ratelimit
from apps.core.errors import validated
from apps.core.pagination import PageQuerySerializer, newest_first
from apps.platform_admin.access import PlatformAPIView
from apps.platform_admin.permissions import PlatformPermission

from . import services
from .models import RestaurantApplication
from .tasks import send_application_received

PER_ADDRESS_PER_HOUR = 5
PER_EMAIL_PER_DAY = 3

Status = RestaurantApplication.Status


class ApplicationFormSerializer(serializers.ModelSerializer):
    class Meta:
        model = RestaurantApplication
        fields = [
            "restaurant_name",
            "contact_name",
            "email",
            "phone",
            "city",
            "address",
            "message",
        ]

    def validate_email(self, value):
        return value.lower()


class TrackingSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=500, write_only=True)


class ApplicationStatusSerializer(serializers.ModelSerializer):
    """What the applicant sees."""

    class Meta:
        model = RestaurantApplication
        fields = ["restaurant_name", "status", "reason", "created_at", "decided_at"]
        read_only_fields = fields


class ApplicationReviewSerializer(serializers.ModelSerializer):
    """What a reviewer sees."""

    class Meta:
        model = RestaurantApplication
        fields = [
            "id",
            *ApplicationFormSerializer.Meta.fields,
            "status",
            "reason",
            "created_restaurant",
            "created_at",
            "confirmed_at",
            "decided_at",
        ]
        read_only_fields = fields


class ApplicationPageSerializer(serializers.Serializer):
    results = ApplicationReviewSerializer(many=True)
    next_cursor = serializers.UUIDField(allow_null=True)


class ApplicationFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["pending", "approved", "rejected"], required=False)


class ApproveSerializer(serializers.Serializer):
    slug = serializers.SlugField(max_length=60, required=False, help_text="Chosen if left out")

    def validate_slug(self, value):
        return value.lower()


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, help_text="The applicant will see this")


# --- public --------------------------------------------------------------------------------


class ApplyView(APIView):
    """The public form. It always answers the same, whatever is known about the address."""

    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="application_submit",
        request=ApplicationFormSerializer,
        responses={202: None},
    )
    def post(self, request):
        if settings.SINGLE_RESTAURANT:
            raise NotFound()
        data = validated(ApplicationFormSerializer, request.data)
        ratelimit.hit(
            "apply.address",
            ratelimit.client_address(request),
            limit=PER_ADDRESS_PER_HOUR,
            window=timedelta(hours=1),
        )
        ratelimit.hit(
            "apply.email", data["email"], limit=PER_EMAIL_PER_DAY, window=timedelta(days=1)
        )
        application = RestaurantApplication.objects.create(**data)
        send_application_received.enqueue(application_id=str(application.id))
        return Response(status=status.HTTP_202_ACCEPTED)


class ApplicationStatusView(APIView):
    """Opens the link from the email. The first visit also confirms the application."""

    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="application_status",
        request=TrackingSerializer,
        responses=ApplicationStatusSerializer,
    )
    def post(self, request):
        token = validated(TrackingSerializer, request.data)["token"]
        application = services.open_tracking_link(token)
        return Response(ApplicationStatusSerializer(application).data)


# --- review --------------------------------------------------------------------------------


class ReviewView(PlatformAPIView):
    required_permission = PlatformPermission.APPLICATION_REVIEW


class ApplicationListView(ReviewView):
    @extend_schema(
        operation_id="platform_application_list",
        parameters=[ApplicationFilterSerializer, PageQuerySerializer],
        responses=ApplicationPageSerializer,
    )
    def get(self, request):
        filters = validated(ApplicationFilterSerializer, request.query_params)
        confirmed = RestaurantApplication.objects.exclude(status=Status.UNCONFIRMED)
        page, cursor = newest_first(confirmed.filter(**filters), request)
        results = ApplicationReviewSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})


class ApplicationDetailView(ReviewView):
    @extend_schema(
        operation_id="platform_application_detail", responses=ApplicationReviewSerializer
    )
    def get(self, request, application_id):
        application = (
            RestaurantApplication.objects.exclude(status=Status.UNCONFIRMED)
            .filter(id=application_id)
            .first()
        )
        if application is None:
            raise NotFound()
        return Response(ApplicationReviewSerializer(application).data)


class ApplicationApproveView(ReviewView):
    @extend_schema(
        operation_id="platform_application_approve",
        request=ApproveSerializer,
        responses=ApplicationReviewSerializer,
    )
    def post(self, request, application_id):
        application = services.approve(
            request=request,
            application_id=application_id,
            is_platform_owner=self.access.role == "owner",
            **validated(ApproveSerializer, request.data),
        )
        return Response(ApplicationReviewSerializer(application).data)


class ApplicationRejectView(ReviewView):
    @extend_schema(
        operation_id="platform_application_reject",
        request=RejectSerializer,
        responses=ApplicationReviewSerializer,
    )
    def post(self, request, application_id):
        application = services.reject(
            request=request,
            application_id=application_id,
            is_platform_owner=self.access.role == "owner",
            **validated(RejectSerializer, request.data),
        )
        return Response(ApplicationReviewSerializer(application).data)


class OwnerInvitationResendView(ReviewView):
    """Send the owner's invitation again, if the applicant lost it or it expired."""

    @extend_schema(operation_id="platform_application_resend", request=None, responses={202: None})
    def post(self, request, application_id):
        services.resend_owner_invitation(application_id=application_id)
        return Response(status=status.HTTP_202_ACCEPTED)
