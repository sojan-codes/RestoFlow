from datetime import timedelta

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.api import ANY_MEMBER, BranchAPIView, TenantAPIView
from apps.access.permissions import Permission
from apps.access.resources import audit, audit_change, save_or_conflict
from apps.audit.log import Action
from apps.core import ratelimit
from apps.core.errors import validated
from apps.core.pagination import PageQuerySerializer, newest_first

from .models import Branch, Restaurant, RestaurantProfile
from .public import PublicRestaurantView
from .serializers import (
    BranchListSerializer,
    BranchSerializer,
    ListedRestaurantPageSerializer,
    ListedRestaurantSerializer,
    PublicRestaurantSerializer,
    RestaurantSearchSerializer,
    RestaurantSerializer,
    RestaurantSettingsSerializer,
)

PUBLIC_FIELDS = ["name", "currency", "city", "cuisine", "is_listed"]
PROFILE_FIELDS = ["description", "phone", "email"]


class RestaurantDetailView(TenantAPIView):
    required_permissions = {"GET": ANY_MEMBER}

    @extend_schema(operation_id="restaurant_detail", responses=RestaurantSerializer)
    def get(self, request, restaurant_id):
        return Response(RestaurantSerializer(self.access.restaurant).data)


class RestaurantSettingsView(TenantAPIView):
    required_permissions = {
        "GET": Permission.RESTAURANT_SETTINGS,
        "PUT": Permission.RESTAURANT_SETTINGS,
    }

    def current(self):
        restaurant = Restaurant.objects.get(id=self.access.restaurant.id)
        profile = RestaurantProfile.current()
        data = {field: getattr(restaurant, field) for field in PUBLIC_FIELDS}
        return restaurant, profile, data | {f: getattr(profile, f) for f in PROFILE_FIELDS}

    @extend_schema(operation_id="restaurant_settings", responses=RestaurantSettingsSerializer)
    def get(self, request, restaurant_id):
        return Response(RestaurantSettingsSerializer(self.current()[2]).data)

    @extend_schema(
        operation_id="restaurant_settings_change",
        request=RestaurantSettingsSerializer,
        responses=RestaurantSettingsSerializer,
    )
    def put(self, request, restaurant_id):
        data = validated(RestaurantSettingsSerializer, request.data)
        restaurant, profile, before = self.current()
        for field in PUBLIC_FIELDS:
            setattr(restaurant, field, data[field])
        for field in PROFILE_FIELDS:
            setattr(profile, field, data[field])
        restaurant.save(update_fields=[*PUBLIC_FIELDS, "updated_at"])
        profile.save()
        audit_change(self, restaurant, before, dict(data), values=("name", "currency"))
        return Response(RestaurantSettingsSerializer(data).data)


class BranchListView(TenantAPIView):
    """Branches the signed-in member may work at."""

    required_permissions = {"GET": ANY_MEMBER, "POST": Permission.BRANCH_MANAGE}

    @extend_schema(operation_id="branch_list", responses=BranchListSerializer)
    def get(self, request, restaurant_id):
        branches = self.access.branches().order_by("name")
        return Response({"results": BranchSerializer(branches, many=True).data})

    @extend_schema(
        operation_id="branch_add", request=BranchSerializer, responses={201: BranchSerializer}
    )
    def post(self, request, restaurant_id):
        serializer = BranchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        branch = save_or_conflict(lambda: serializer.save(restaurant=self.access.restaurant))
        audit(self, Action.RECORD_ADDED, branch, name=branch.name)
        return Response(BranchSerializer(branch).data, status=status.HTTP_201_CREATED)


class BranchDetailView(BranchAPIView):
    required_permissions = {"GET": ANY_MEMBER, "PUT": Permission.BRANCH_MANAGE}

    @extend_schema(operation_id="branch_detail", responses=BranchSerializer)
    def get(self, request, restaurant_id, branch_id):
        return Response(BranchSerializer(self.branch).data)

    @extend_schema(
        operation_id="branch_change", request=BranchSerializer, responses=BranchSerializer
    )
    def put(self, request, restaurant_id, branch_id):
        before = BranchSerializer(self.branch).data
        serializer = BranchSerializer(self.branch, data=request.data)
        serializer.is_valid(raise_exception=True)
        branch = save_or_conflict(serializer.save)
        after = BranchSerializer(branch).data
        audit_change(self, branch, before, after, name=branch.name, values=("name", "is_active"))
        return Response(after)


# --- for guests ----------------------------------------------------------------------------


class ListedRestaurantsView(APIView):
    """Restaurants whose owners chose to be listed. Only what the restaurant table holds."""

    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="public_restaurants",
        parameters=[RestaurantSearchSerializer, PageQuerySerializer],
        responses=ListedRestaurantPageSerializer,
    )
    def get(self, request):
        ratelimit.hit(
            "discovery", ratelimit.client_address(request), limit=300, window=timedelta(hours=1)
        )
        query = validated(RestaurantSearchSerializer, request.query_params).get("q", "")
        found = Restaurant.objects.filter(status=Restaurant.Status.ACTIVE, is_listed=True)
        for word in query.split()[:5]:
            found = found.filter(
                Q(name__icontains=word) | Q(city__icontains=word) | Q(cuisine__icontains=word)
            )
        page, cursor = newest_first(found, request)
        results = ListedRestaurantSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})


class PublicPageView(PublicRestaurantView):
    @extend_schema(operation_id="public_restaurant", responses=PublicRestaurantSerializer)
    def get(self, request, slug):
        self.restaurant.profile = RestaurantProfile.objects.first() or RestaurantProfile()
        self.restaurant.branches = Branch.objects.filter(is_active=True).order_by("name")
        return Response(PublicRestaurantSerializer(self.restaurant).data)
