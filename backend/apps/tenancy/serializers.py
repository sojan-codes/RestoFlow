from rest_framework import serializers

from .models import Branch, Restaurant


class RestaurantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Restaurant
        fields = ["id", "name", "slug", "status", "currency"]
        read_only_fields = fields


class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "name", "address", "timezone"]
        read_only_fields = fields


class BranchListSerializer(serializers.Serializer):
    results = BranchSerializer(many=True)
