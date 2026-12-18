from collections import Counter
from datetime import timedelta

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import ratelimit
from apps.core.errors import validated
from apps.core.images import image_url
from apps.tenancy.serializers import CUISINES

from . import services
from .models import ListedDish, Listing


class SearchSerializer(serializers.Serializer):
    q = serializers.CharField(max_length=100, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    cuisine = serializers.ChoiceField(choices=CUISINES, required=False)
    open_now = serializers.BooleanField(default=False)
    pickup = serializers.BooleanField(default=False)
    sort = serializers.ChoiceField(choices=["popular", "near", "new", "rating"], default="popular")
    # Used for this answer only, and never stored.
    latitude = serializers.FloatField(min_value=-90, max_value=90, required=False)
    longitude = serializers.FloatField(min_value=-180, max_value=180, required=False)
    offset = serializers.IntegerField(min_value=0, max_value=services.MOST, default=0)
    limit = serializers.IntegerField(min_value=1, max_value=48, default=24)


class ListingSerializer(serializers.ModelSerializer):
    cover_image = serializers.SerializerMethodField()
    logo = serializers.SerializerMethodField()
    is_open = serializers.BooleanField()
    distance_km = serializers.SerializerMethodField()

    class Meta:
        model = Listing
        fields = [
            "id",
            "name",
            "slug",
            "branch_name",
            "city",
            "address",
            "cuisines",
            "cover_image",
            "logo",
            "currency",
            "accepts_pickup",
            "typical_price",
            "rating",
            "review_count",
            "is_open",
            "distance_km",
        ]
        read_only_fields = fields

    def get_cover_image(self, listing) -> str | None:
        return image_url(listing.cover_image)

    def get_logo(self, listing) -> str | None:
        return image_url(listing.logo)

    def get_distance_km(self, listing) -> float | None:
        return None if listing.distance is None else round(listing.distance, 1)


class ListedDishSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()
    restaurant = serializers.CharField(source="listing.name")
    slug = serializers.CharField(source="listing.slug")
    branch_id = serializers.UUIDField(source="listing.id")
    currency = serializers.CharField(source="listing.currency")

    class Meta:
        model = ListedDish
        fields = ["id", "name", "price", "image", "restaurant", "slug", "branch_id", "currency"]
        read_only_fields = fields

    def get_image(self, dish) -> str | None:
        return image_url(dish.image)


class SearchResultSerializer(serializers.Serializer):
    results = ListingSerializer(many=True)
    total = serializers.IntegerField()


class CountSerializer(serializers.Serializer):
    name = serializers.CharField()
    places = serializers.IntegerField()


class DiscoverHomeSerializer(serializers.Serializer):
    cities = CountSerializer(many=True)
    cuisines = CountSerializer(many=True)
    popular = ListingSerializer(many=True)
    newest = ListingSerializer(many=True)
    dishes = ListedDishSerializer(many=True)


class DiscoverView(APIView):
    """Open to everyone, so it is limited by address."""

    permission_classes = [AllowAny]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        ratelimit.hit(
            "discover", ratelimit.client_address(request), limit=1200, window=timedelta(hours=1)
        )


class DiscoverSearchView(DiscoverView):
    @extend_schema(
        operation_id="discover",
        parameters=[SearchSerializer],
        responses=SearchResultSerializer,
    )
    def get(self, request):
        data = dict(validated(SearchSerializer, request.query_params))
        offset, limit = data.pop("offset"), data.pop("limit")
        latitude, longitude = data.pop("latitude", None), data.pop("longitude", None)
        near = None if None in (latitude, longitude) else (latitude, longitude)
        found = services.search(**data, near=near)
        page = ListingSerializer(found[offset : offset + limit], many=True).data
        return Response({"results": page, "total": len(found)})


class DiscoverHomeView(DiscoverView):
    """What the start page shows before anyone searches."""

    @extend_schema(operation_id="discover_home", responses=DiscoverHomeSerializer)
    def get(self, request):
        everything = services.search()
        # A restaurant with several branches takes one place, its busiest.
        places = list({x.place: x for x in reversed(everything)}.values())[::-1]
        cities = Counter(x.city for x in everything if x.city)
        cuisines = Counter(name for x in everything for name in x.cuisines)
        newest = sorted(places, key=lambda x: x.listed_since, reverse=True)
        data = {
            "cities": [{"name": n, "places": c} for n, c in cities.most_common(12)],
            "cuisines": [{"name": n, "places": c} for n, c in cuisines.most_common(20)],
            "popular": places[:8],
            "newest": newest[:8],
            "dishes": services.popular_dishes(12),
        }
        return Response(DiscoverHomeSerializer(data).data)
