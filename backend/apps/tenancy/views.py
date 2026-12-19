from datetime import timedelta

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.api import MEMBER_OR_SUPPORT, BranchAPIView, TenantAPIView
from apps.access.permissions import Permission
from apps.access.resources import audit, audit_change, save_or_conflict
from apps.audit.log import Action
from apps.core import ratelimit
from apps.core.errors import validated
from apps.core.images import ImageUploadSerializer, delete_image, store_image
from apps.core.pagination import PageQuerySerializer, newest_first
from apps.discovery.tasks import refresh_listing
from apps.website.services import public_site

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

PUBLIC_FIELDS = ["name", "currency", "city", "cuisines", "is_listed"]
PROFILE_FIELDS = ["description", "phone", "email"]
IMAGES = ["cover_image", "logo"]


class RestaurantDetailView(TenantAPIView):
    required_permissions = {"GET": MEMBER_OR_SUPPORT}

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
        data = {field: getattr(restaurant, field) for field in [*PUBLIC_FIELDS, *IMAGES]}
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
        refresh_listing.enqueue(restaurant_id=str(restaurant.id))
        return Response(RestaurantSettingsSerializer(self.current()[2]).data)


class RestaurantImageView(TenantAPIView):
    """The cover picture or the logo. Sending no picture removes it."""

    required_permissions = {"POST": Permission.RESTAURANT_SETTINGS}
    parser_classes = [MultiPartParser]
    field = None

    def save(self, request):
        restaurant = Restaurant.objects.select_for_update().get(id=self.access.restaurant.id)
        old, new = getattr(restaurant, self.field), ""
        if "image" in request.data:
            file = validated(ImageUploadSerializer, request.data)["image"]
            side = 600 if self.field == "logo" else 1800
            new = store_image(file, restaurant_id=restaurant.id, longest_side=side)
        setattr(restaurant, self.field, new)
        restaurant.save(update_fields=[self.field, "updated_at"])
        delete_image(old)
        audit_change(self, restaurant, {}, {self.field: "changed"})
        refresh_listing.enqueue(restaurant_id=str(restaurant.id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class RestaurantCoverView(RestaurantImageView):
    field = "cover_image"

    @extend_schema(
        operation_id="restaurant_cover",
        request={"multipart/form-data": ImageUploadSerializer},
        responses={204: None},
    )
    def post(self, request, restaurant_id):
        return self.save(request)


class RestaurantLogoView(RestaurantImageView):
    field = "logo"

    @extend_schema(
        operation_id="restaurant_logo",
        request={"multipart/form-data": ImageUploadSerializer},
        responses={204: None},
    )
    def post(self, request, restaurant_id):
        return self.save(request)


class BranchListView(TenantAPIView):
    """Branches the signed-in member may work at."""

    required_permissions = {"GET": MEMBER_OR_SUPPORT, "POST": Permission.BRANCH_MANAGE}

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
        # Locked, so two requests at once cannot both be the last one allowed.
        restaurant = Restaurant.objects.select_for_update(of=("self",)).get(id=restaurant_id)
        restaurant.require_room("max_branches", Branch.objects.filter(is_active=True).count())
        branch = save_or_conflict(lambda: serializer.save(restaurant=restaurant))
        audit(self, Action.RECORD_ADDED, branch, name=branch.name)
        refresh_listing.enqueue(restaurant_id=str(restaurant_id))
        return Response(BranchSerializer(branch).data, status=status.HTTP_201_CREATED)


class BranchDetailView(BranchAPIView):
    required_permissions = {"GET": MEMBER_OR_SUPPORT, "PUT": Permission.BRANCH_MANAGE}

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
        refresh_listing.enqueue(restaurant_id=str(restaurant_id))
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
                Q(name__icontains=word)
                | Q(city__icontains=word)
                | Q(cuisines__contains=[word.lower()])
            )
        page, cursor = newest_first(found, request)
        results = ListedRestaurantSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})


class PublicPageView(PublicRestaurantView):
    @extend_schema(operation_id="public_restaurant", responses=PublicRestaurantSerializer)
    def get(self, request, slug):
        self.restaurant.profile = RestaurantProfile.objects.first() or RestaurantProfile()
        self.restaurant.branches = Branch.objects.filter(is_active=True).order_by("name")
        self.restaurant.site = public_site()
        return Response(PublicRestaurantSerializer(self.restaurant).data)
