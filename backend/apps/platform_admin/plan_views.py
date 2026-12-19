"""Plans, and whether everything around the app is running. For the platform's own staff."""

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.core.errors import validated
from apps.tenancy.models import Plan

from . import services, system
from .access import PlatformAPIView
from .permissions import PlatformPermission
from .serializers import PlatformRestaurantSerializer


class PlanSerializer(serializers.ModelSerializer):
    features = serializers.ListField(child=serializers.ChoiceField(choices=Plan.Feature.choices))
    max_branches = serializers.IntegerField(min_value=1, max_value=1000, allow_null=True)
    max_members = serializers.IntegerField(min_value=1, max_value=10_000, allow_null=True)
    # Declared, because a new default replaces the old one instead of being a duplicate.
    is_default = serializers.BooleanField(default=False)
    restaurants = serializers.SerializerMethodField(help_text="How many are on it")

    class Meta:
        model = Plan
        fields = [
            "id",
            "name",
            "max_branches",
            "max_members",
            "features",
            "is_default",
            "restaurants",
        ]

    def get_restaurants(self, plan) -> int:
        return plan.restaurants.count()


class PlanListSerializer(serializers.Serializer):
    results = PlanSerializer(many=True)


class PlanChoiceSerializer(serializers.Serializer):
    plan_id = serializers.UUIDField(allow_null=True, help_text="Empty for no limits")


def find_plan(plan_id):
    plan = Plan.objects.filter(id=plan_id).first()
    if plan is None:
        raise NotFound()
    return plan


class PlanListView(PlatformAPIView):
    required_permission = PlatformPermission.RESTAURANT_VIEW

    @extend_schema(operation_id="plan_list", responses=PlanListSerializer)
    def get(self, request):
        return Response(PlanListSerializer({"results": Plan.objects.order_by("name")}).data)


class PlanAddView(PlatformAPIView):
    required_permission = PlatformPermission.SETTINGS_MANAGE

    @extend_schema(operation_id="plan_add", request=PlanSerializer, responses={201: PlanSerializer})
    def post(self, request):
        serializer = PlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = services.save_plan(request=request, serializer=serializer)
        return Response(PlanSerializer(plan).data, status=status.HTTP_201_CREATED)


class PlanDetailView(PlatformAPIView):
    required_permission = PlatformPermission.SETTINGS_MANAGE

    @extend_schema(operation_id="plan_change", request=PlanSerializer, responses=PlanSerializer)
    def put(self, request, plan_id):
        serializer = PlanSerializer(find_plan(plan_id), data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = services.save_plan(request=request, serializer=serializer)
        return Response(PlanSerializer(plan).data)


class PlanRemoveView(PlatformAPIView):
    required_permission = PlatformPermission.SETTINGS_MANAGE

    @extend_schema(operation_id="plan_remove", request=None, responses={204: None})
    def post(self, request, plan_id):
        services.remove_plan(request=request, plan_id=plan_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RestaurantPlanView(PlatformAPIView):
    required_permission = PlatformPermission.RESTAURANT_MANAGE

    @extend_schema(
        operation_id="platform_restaurant_plan",
        request=PlanChoiceSerializer,
        responses=PlatformRestaurantSerializer,
    )
    def post(self, request, restaurant_id):
        plan_id = validated(PlanChoiceSerializer, request.data)["plan_id"]
        plan = find_plan(plan_id) if plan_id else None
        restaurant = services.choose_plan(request=request, restaurant_id=restaurant_id, plan=plan)
        return Response(PlatformRestaurantSerializer(restaurant).data)


class SystemStatusSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    problems = serializers.ListField(child=serializers.CharField())
    database_megabytes = serializers.IntegerField(required=False)
    live_events = serializers.BooleanField(
        allow_null=True, required=False, help_text="Empty without Redis"
    )
    jobs_waiting = serializers.IntegerField(required=False)
    oldest_job_minutes = serializers.IntegerField(required=False)
    failed_jobs = serializers.IntegerField(required=False, help_text="In the last day")
    last_housekeeping_at = serializers.DateTimeField(allow_null=True, required=False)
    free_disk_percent = serializers.IntegerField(allow_null=True, required=False)


class SystemStatusView(PlatformAPIView):
    required_permission = PlatformPermission.SETTINGS_MANAGE

    @extend_schema(operation_id="platform_system", responses=SystemStatusSerializer)
    def get(self, request):
        return Response(SystemStatusSerializer(system.status()).data)
