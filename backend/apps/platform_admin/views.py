from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.audit.log import Action
from apps.audit.models import AuditLog
from apps.audit.serializers import AuditFilterSerializer
from apps.core.errors import validated
from apps.core.pagination import PageQuerySerializer, newest_first
from apps.tenancy.models import Restaurant

from . import services
from .access import PlatformAPIView
from .models import PlatformSettings, PlatformStaff
from .permissions import PlatformPermission
from .serializers import (
    AuditLogPageSerializer,
    AuditLogSerializer,
    PlatformRestaurantPageSerializer,
    PlatformRestaurantSerializer,
    PlatformSettingsSerializer,
    StaffAppointSerializer,
    StaffChangeSerializer,
    StaffListSerializer,
    StaffSerializer,
    SuspendSerializer,
)


def staff_queryset():
    return PlatformStaff.objects.select_related("user").prefetch_related("granted_permissions")


def staff_response(staff, code=status.HTTP_200_OK):
    return Response(StaffSerializer(staff_queryset().get(id=staff.id)).data, status=code)


class StaffListView(PlatformAPIView):
    required_permission = PlatformPermission.STAFF_MANAGE

    @extend_schema(operation_id="platform_staff_list", responses=StaffListSerializer)
    def get(self, request):
        staff = staff_queryset().order_by("-is_active", "id")
        return Response({"results": StaffSerializer(staff, many=True).data})

    @extend_schema(
        operation_id="platform_staff_appoint",
        request=StaffAppointSerializer,
        responses={201: StaffSerializer},
    )
    def post(self, request):
        data = validated(StaffAppointSerializer, request.data)
        staff = services.appoint_staff(
            request=request,
            user=data["user"],
            role=data["role"],
            permissions=data["permissions"],
        )
        return staff_response(staff, status.HTTP_201_CREATED)


class StaffDetailView(PlatformAPIView):
    required_permission = PlatformPermission.STAFF_MANAGE

    @extend_schema(
        operation_id="platform_staff_change",
        request=StaffChangeSerializer,
        responses=StaffSerializer,
    )
    def put(self, request, staff_id):
        data = validated(StaffChangeSerializer, request.data)
        return staff_response(services.change_staff(request=request, staff_id=staff_id, **data))


class StaffRemoveView(PlatformAPIView):
    required_permission = PlatformPermission.STAFF_MANAGE

    @extend_schema(operation_id="platform_staff_remove", request=None, responses={204: None})
    def post(self, request, staff_id):
        services.remove_staff(request=request, staff_id=staff_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RestaurantListView(PlatformAPIView):
    required_permission = PlatformPermission.RESTAURANT_VIEW

    @extend_schema(
        operation_id="platform_restaurant_list",
        parameters=[PageQuerySerializer],
        responses=PlatformRestaurantPageSerializer,
    )
    def get(self, request):
        page, cursor = newest_first(Restaurant.objects.select_related("plan"), request)
        results = PlatformRestaurantSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})


class RestaurantDetailView(PlatformAPIView):
    required_permission = PlatformPermission.RESTAURANT_VIEW

    @extend_schema(
        operation_id="platform_restaurant_detail", responses=PlatformRestaurantSerializer
    )
    def get(self, request, restaurant_id):
        restaurant = Restaurant.objects.filter(id=restaurant_id).first()
        if restaurant is None:
            raise NotFound()
        return Response(PlatformRestaurantSerializer(restaurant).data)


class RestaurantSuspendView(PlatformAPIView):
    required_permission = PlatformPermission.RESTAURANT_MANAGE

    @extend_schema(
        operation_id="platform_restaurant_suspend",
        request=SuspendSerializer,
        responses=PlatformRestaurantSerializer,
    )
    def post(self, request, restaurant_id):
        restaurant = services.set_restaurant_status(
            request=request,
            restaurant_id=restaurant_id,
            status=Restaurant.Status.SUSPENDED,
            action=Action.RESTAURANT_SUSPENDED,
            reason=validated(SuspendSerializer, request.data)["reason"],
        )
        return Response(PlatformRestaurantSerializer(restaurant).data)


class RestaurantReinstateView(PlatformAPIView):
    required_permission = PlatformPermission.RESTAURANT_MANAGE

    @extend_schema(
        operation_id="platform_restaurant_reinstate",
        request=None,
        responses=PlatformRestaurantSerializer,
    )
    def post(self, request, restaurant_id):
        restaurant = services.set_restaurant_status(
            request=request,
            restaurant_id=restaurant_id,
            status=Restaurant.Status.ACTIVE,
            action=Action.RESTAURANT_REINSTATED,
        )
        return Response(PlatformRestaurantSerializer(restaurant).data)


class AuditLogView(PlatformAPIView):
    """Platform events only. PostgreSQL hides restaurants' internal events here."""

    required_permission = PlatformPermission.AUDIT_VIEW

    @extend_schema(
        operation_id="platform_audit_log",
        parameters=[AuditFilterSerializer, PageQuerySerializer],
        responses=AuditLogPageSerializer,
    )
    def get(self, request):
        filters = validated(AuditFilterSerializer, request.query_params)
        page, cursor = newest_first(
            AuditLog.objects.select_related("actor").filter(**filters), request
        )
        results = AuditLogSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})


class SettingsView(PlatformAPIView):
    required_permission = PlatformPermission.SETTINGS_MANAGE

    @extend_schema(operation_id="platform_settings", responses=PlatformSettingsSerializer)
    def get(self, request):
        current = PlatformSettings.objects.first() or PlatformSettings()
        return Response(PlatformSettingsSerializer(current).data)

    @extend_schema(
        operation_id="platform_settings_change",
        request=PlatformSettingsSerializer,
        responses=PlatformSettingsSerializer,
    )
    def put(self, request):
        data = validated(PlatformSettingsSerializer, request.data)
        return Response(
            PlatformSettingsSerializer(services.change_settings(request=request, **data)).data
        )
