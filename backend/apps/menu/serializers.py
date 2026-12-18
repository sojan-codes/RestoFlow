from rest_framework import serializers

from apps.access.resources import money
from apps.core.images import image_url

from .models import MenuCategory, MenuItem, Option, OptionGroup


class MenuCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = MenuCategory
        fields = ["id", "name", "position"]
        read_only_fields = ["id"]


class OptionSerializer(serializers.ModelSerializer):
    # Sent back when changing a dish, so that an existing choice stays the same one.
    id = serializers.UUIDField(required=False)
    price_change = money(min_value=None, default=0)

    class Meta:
        model = Option
        fields = ["id", "name", "price_change"]


class OptionGroupSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(required=False)
    min_choices = serializers.IntegerField(min_value=0, max_value=20, default=0)
    max_choices = serializers.IntegerField(min_value=1, max_value=20, default=1)
    options = OptionSerializer(many=True, allow_empty=False, max_length=50)

    class Meta:
        model = OptionGroup
        fields = ["id", "name", "min_choices", "max_choices", "options"]

    def validate(self, data):
        if data["min_choices"] > data["max_choices"]:
            raise serializers.ValidationError("The minimum cannot be more than the maximum.")
        if data["min_choices"] > len(data["options"]):
            raise serializers.ValidationError("There are fewer choices than the minimum.")
        return data


class MenuItemSerializer(serializers.ModelSerializer):
    price = money()
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=MenuCategory.objects, source="category"
    )
    image = serializers.SerializerMethodField()
    option_groups = OptionGroupSerializer(many=True, default=list, max_length=20)

    class Meta:
        model = MenuItem
        fields = [
            "id",
            "category_id",
            "name",
            "description",
            "price",
            "position",
            "image",
            "option_groups",
        ]
        read_only_fields = ["id"]

    def get_image(self, item) -> str | None:
        return image_url(item.image)

    def validate_category_id(self, category):
        if category.is_archived:
            raise serializers.ValidationError("This category was removed.")
        return category

    def validate(self, data):
        lowest = data["price"]
        for group in data["option_groups"]:
            changes = sorted(option["price_change"] for option in group["options"])
            lowest += sum(change for change in changes[: group["max_choices"]] if change < 0)
        if lowest < 0:
            raise serializers.ValidationError(
                {"option_groups": ["Some choices would make the price less than zero."]}
            )
        return data


class OfferSerializer(serializers.Serializer):
    """A dish as a branch sells it."""

    id = serializers.UUIDField(source="item.id")
    category_id = serializers.UUIDField(source="item.category_id")
    name = serializers.CharField(source="item.name")
    description = serializers.CharField(source="item.description")
    image = serializers.SerializerMethodField()
    price = money()
    is_available = serializers.BooleanField()
    option_groups = OptionGroupSerializer(source="item.option_groups", many=True)

    def get_image(self, offer) -> str | None:
        return image_url(offer.item.image)


class BranchOfferSerializer(OfferSerializer):
    """The same for staff, who also see whether the price is the branch's own."""

    menu_price = money(source="item.price")
    price_override = money(allow_null=True)


class AvailabilitySerializer(serializers.Serializer):
    is_available = serializers.BooleanField()


class BranchPriceSerializer(serializers.Serializer):
    price_override = money(allow_null=True, help_text="null means the price of the menu")


class BranchMenuSerializer(serializers.Serializer):
    categories = MenuCategorySerializer(many=True)
    items = BranchOfferSerializer(many=True)


class PublicMenuSerializer(serializers.Serializer):
    categories = MenuCategorySerializer(many=True)
    items = OfferSerializer(many=True)


class OrderOfCategoriesSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.UUIDField(), max_length=200)
