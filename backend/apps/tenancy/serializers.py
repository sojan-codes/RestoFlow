from rest_framework import serializers

from .models import Branch, Restaurant, RestaurantProfile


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
    cuisine = serializers.CharField(max_length=100, allow_blank=True)
    is_listed = serializers.BooleanField()
    description = serializers.CharField(max_length=2000, allow_blank=True)
    phone = serializers.CharField(max_length=30, allow_blank=True)
    email = serializers.EmailField(allow_blank=True)


class ListedRestaurantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Restaurant
        fields = ["name", "slug", "city", "cuisine"]
        read_only_fields = fields


class ListedRestaurantPageSerializer(serializers.Serializer):
    results = ListedRestaurantSerializer(many=True)
    next_cursor = serializers.UUIDField(allow_null=True)


class RestaurantSearchSerializer(serializers.Serializer):
    q = serializers.CharField(max_length=100, required=False)


class PublicBranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "name", "address", "phone", "timezone", "opening_hours"]
        read_only_fields = fields


class PublicProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = RestaurantProfile
        fields = ["description", "phone", "email"]
        read_only_fields = fields


class PublicRestaurantSerializer(serializers.ModelSerializer):
    profile = PublicProfileSerializer()
    branches = PublicBranchSerializer(many=True)

    class Meta:
        model = Restaurant
        fields = ["name", "slug", "currency", "city", "cuisine", "profile", "branches"]
        read_only_fields = fields
