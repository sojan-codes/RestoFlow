from rest_framework import serializers

from apps.core.images import image_url
from apps.website.serializers import PublicSiteSerializer

from .models import Branch, Plan, Restaurant, RestaurantProfile

# A fixed list, so that guests can browse by it.
CUISINES = [
    "nepali",
    "newari",
    "thakali",
    "momo",
    "indian",
    "tibetan",
    "chinese",
    "japanese",
    "korean",
    "thai",
    "italian",
    "pizza",
    "burgers",
    "barbecue",
    "seafood",
    "vegetarian",
    "bakery",
    "cafe",
    "desserts",
    "drinks",
]


class RestaurantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Restaurant
        fields = ["id", "name", "slug", "status", "currency"]
        read_only_fields = fields


class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = [
            "id",
            "name",
            "address",
            "phone",
            "timezone",
            "opening_hours",
            "accepts_pickup",
            "latitude",
            "longitude",
            "day_starts_at",
            "is_active",
        ]
        read_only_fields = ["id"]


class BranchListSerializer(serializers.Serializer):
    results = BranchSerializer(many=True)


class RestaurantSettingsSerializer(serializers.Serializer):
    """What an owner can change. The web address stays, because it is printed on tables."""

    name = serializers.CharField(max_length=150)
    currency = serializers.RegexField(r"^[A-Z]{3}$")
    city = serializers.CharField(max_length=100, allow_blank=True)
    cuisines = serializers.ListField(child=serializers.ChoiceField(choices=CUISINES), max_length=5)
    is_listed = serializers.BooleanField()
    description = serializers.CharField(max_length=2000, allow_blank=True)
    phone = serializers.CharField(max_length=30, allow_blank=True)
    email = serializers.EmailField(allow_blank=True)
    cover_image = serializers.SerializerMethodField()
    logo = serializers.SerializerMethodField()

    def get_cover_image(self, data) -> str | None:
        return image_url(data["cover_image"])

    def get_logo(self, data) -> str | None:
        return image_url(data["logo"])


class ListedRestaurantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Restaurant
        fields = ["name", "slug", "city", "cuisines"]
        read_only_fields = fields


class ListedRestaurantPageSerializer(serializers.Serializer):
    results = ListedRestaurantSerializer(many=True)
    next_cursor = serializers.UUIDField(allow_null=True)


class RestaurantSearchSerializer(serializers.Serializer):
    q = serializers.CharField(max_length=100, required=False)


class PublicBranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = [
            "id",
            "name",
            "address",
            "phone",
            "timezone",
            "opening_hours",
            "accepts_pickup",
            "latitude",
            "longitude",
        ]
        read_only_fields = fields


class PublicProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = RestaurantProfile
        fields = ["description", "phone", "email"]
        read_only_fields = fields


class PublicRestaurantSerializer(serializers.ModelSerializer):
    profile = PublicProfileSerializer()
    branches = PublicBranchSerializer(many=True)
    site = PublicSiteSerializer()
    takes_reservations = serializers.SerializerMethodField()
    cover_image = serializers.SerializerMethodField()
    logo = serializers.SerializerMethodField()

    class Meta:
        model = Restaurant
        fields = [
            "name",
            "slug",
            "currency",
            "city",
            "cuisines",
            "cover_image",
            "logo",
            "profile",
            "branches",
            "site",
            "takes_reservations",
        ]
        read_only_fields = fields

    def get_cover_image(self, restaurant) -> str | None:
        return image_url(restaurant.cover_image)

    def get_logo(self, restaurant) -> str | None:
        return image_url(restaurant.logo)

    def get_takes_reservations(self, restaurant) -> bool:
        return restaurant.has_feature(Plan.Feature.RESERVATIONS)
