from decimal import Decimal

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.access.api import BranchAPIView, TenantAPIView
from apps.access.permissions import Permission
from apps.access.resources import audit, audit_change, list_of, money
from apps.audit.log import Action
from apps.core.errors import validated
from apps.core.pagination import PageQuerySerializer, newest_first
from apps.menu.models import MenuItem, Option

from . import services
from .models import (
    Ingredient,
    Purchase,
    PurchaseLine,
    RecipeLine,
    StockLevel,
    StockMovement,
    Supplier,
)

P = Permission


def amount(**options):
    return serializers.DecimalField(max_digits=12, decimal_places=3, **options)


SOME = {"min_value": Decimal("0.001")}


class IngredientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ingredient
        fields = ["id", "name", "unit"]
        read_only_fields = ["id"]


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ["id", "name", "contact_name", "phone", "email", "note"]
        read_only_fields = ["id"]


def ingredient_field():
    return serializers.PrimaryKeyRelatedField(queryset=Ingredient.objects, source="ingredient")


def refuse_twice(lines):
    ids = [line["ingredient"].id for line in lines]
    if len(set(ids)) != len(ids):
        raise serializers.ValidationError("An ingredient is listed twice.")
    return lines


# --- stock ---------------------------------------------------------------------------------


class StockSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField()
    name = serializers.CharField()
    unit = serializers.ChoiceField(choices=Ingredient.Unit.choices)
    quantity = amount()
    low_stock_at = amount(allow_null=True)
    is_low = serializers.BooleanField()


class StockChangeSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["count", "waste"])
    quantity = amount(min_value=0, help_text="What was counted, or what was lost")
    note = serializers.CharField(max_length=200, allow_blank=True, default="")


class StockLimitSerializer(serializers.Serializer):
    low_stock_at = amount(min_value=0, allow_null=True)


class StockMovementSerializer(serializers.ModelSerializer):
    ingredient = serializers.CharField(source="ingredient.name")
    unit = serializers.CharField(source="ingredient.unit")
    actor = serializers.SerializerMethodField()

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "ingredient",
            "unit",
            "change",
            "balance",
            "reason",
            "note",
            "actor",
            "created_at",
        ]
        read_only_fields = fields

    def get_actor(self, movement) -> str | None:
        return movement.actor.full_name if movement.actor else None


class StockView(BranchAPIView):
    def stock(self):
        levels = {x.ingredient_id: x for x in StockLevel.objects.filter(branch=self.branch)}
        for item in Ingredient.objects.filter(is_archived=False).order_by("name"):
            level = levels.get(item.id)
            quantity = level.quantity if level else Decimal("0.000")
            limit = level.low_stock_at if level else None
            yield {
                "ingredient_id": item.id,
                "name": item.name,
                "unit": item.unit,
                "quantity": quantity,
                "low_stock_at": limit,
                "is_low": limit is not None and quantity <= limit,
            }

    def ingredient(self, ingredient_id):
        found = Ingredient.objects.filter(id=ingredient_id, is_archived=False).first()
        if found is None:
            raise NotFound()
        return found

    def answer(self):
        return Response({"results": StockSerializer(list(self.stock()), many=True).data})


class StockListView(StockView):
    required_permissions = {"GET": P.STOCK_VIEW}

    @extend_schema(operation_id="stock", responses=list_of(StockSerializer))
    def get(self, request, restaurant_id, branch_id):
        return self.answer()


class StockChangeView(StockView):
    """Note a count or a loss."""

    required_permissions = {"POST": P.STOCK_ADJUST}

    @extend_schema(
        operation_id="stock_change",
        request=StockChangeSerializer,
        responses=list_of(StockSerializer),
    )
    def post(self, request, restaurant_id, branch_id, ingredient_id):
        data = validated(StockChangeSerializer, request.data)
        ingredient = self.ingredient(ingredient_id)
        run = services.count if data["kind"] == "count" else services.waste
        run(self.branch, ingredient.id, data["quantity"], note=data["note"], actor=request.user)
        return self.answer()


class StockLimitView(StockView):
    """From which amount on someone should be told."""

    required_permissions = {"POST": P.STOCK_ADJUST}

    @extend_schema(
        operation_id="stock_limit", request=StockLimitSerializer, responses=list_of(StockSerializer)
    )
    def post(self, request, restaurant_id, branch_id, ingredient_id):
        data = validated(StockLimitSerializer, request.data)
        level = services.lock_level(self.branch, self.ingredient(ingredient_id).id)
        level.low_stock_at = data["low_stock_at"]
        level.save()
        return self.answer()


class MovementFilterSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField(required=False)


class StockMovementListView(BranchAPIView):
    required_permissions = {"GET": P.STOCK_VIEW}

    @extend_schema(
        operation_id="stock_movements",
        parameters=[MovementFilterSerializer, PageQuerySerializer],
        responses=list_of(StockMovementSerializer, paged=True),
    )
    def get(self, request, restaurant_id, branch_id):
        rows = StockMovement.objects.filter(branch=self.branch).select_related(
            "ingredient", "actor"
        )
        page, cursor = newest_first(
            rows.filter(**validated(MovementFilterSerializer, request.query_params)), request
        )
        results = StockMovementSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})


# --- recipes -------------------------------------------------------------------------------


class RecipeLineSerializer(serializers.Serializer):
    ingredient_id = ingredient_field()
    quantity = amount(**SOME)


class OptionRecipeSerializer(serializers.Serializer):
    option_id = serializers.UUIDField()
    name = serializers.CharField(read_only=True)
    lines = RecipeLineSerializer(many=True, max_length=50)

    def validate_lines(self, lines):
        return refuse_twice(lines)


class RecipeSerializer(serializers.Serializer):
    """What one portion of a dish uses, and what each choice adds."""

    lines = RecipeLineSerializer(many=True, max_length=50)
    options = OptionRecipeSerializer(many=True, max_length=200, default=list)

    def validate_lines(self, lines):
        return refuse_twice(lines)


class RecipeView(TenantAPIView):
    required_permissions = {"GET": P.MENU_EDIT, "PUT": P.MENU_EDIT}

    def item(self, item_id):
        item = MenuItem.objects.filter(id=item_id, is_archived=False).first()
        if item is None:
            raise NotFound()
        options = Option.objects.filter(group__item=item).order_by("group__position", "position")
        return item, {option.id: option for option in options}

    def answer(self, item, options):
        def lines(**owner):
            rows = RecipeLine.objects.filter(**owner).select_related("ingredient")
            return rows.order_by("ingredient__name")

        data = {
            "lines": lines(item=item),
            "options": [
                {"option_id": o.id, "name": o.name, "lines": lines(option=o)}
                for o in options.values()
            ],
        }
        return Response(RecipeSerializer(data).data)

    @extend_schema(operation_id="recipe", responses=RecipeSerializer)
    def get(self, request, restaurant_id, item_id):
        return self.answer(*self.item(item_id))

    @extend_schema(
        operation_id="recipe_change", request=RecipeSerializer, responses=RecipeSerializer
    )
    def put(self, request, restaurant_id, item_id):
        data = validated(RecipeSerializer, request.data)
        item, options = self.item(item_id)
        services.save_recipe({"item": item}, data["lines"])
        for entry in data["options"]:
            option = options.get(entry["option_id"])
            if option is None:
                raise ValidationError({"options": ["A choice does not exist any more."]})
            services.save_recipe({"option": option}, entry["lines"])
        audit_change(self, item, {}, {"recipe": "changed"}, name=item.name)
        return self.answer(item, options)


# --- purchases -----------------------------------------------------------------------------


class PurchaseLineSerializer(serializers.ModelSerializer):
    ingredient_id = ingredient_field()
    name = serializers.CharField(source="ingredient.name", read_only=True)
    unit = serializers.CharField(source="ingredient.unit", read_only=True)
    quantity = amount(**SOME)
    unit_cost = money()

    class Meta:
        model = PurchaseLine
        fields = ["ingredient_id", "name", "unit", "quantity", "unit_cost"]


class PurchaseSerializer(serializers.ModelSerializer):
    supplier_id = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects, source="supplier")
    supplier = serializers.CharField(source="supplier.name", read_only=True)
    lines = PurchaseLineSerializer(many=True, allow_empty=False, max_length=100)

    class Meta:
        model = Purchase
        fields = [
            "id",
            "supplier_id",
            "supplier",
            "status",
            "reference",
            "note",
            "total",
            "lines",
            "created_at",
            "received_at",
        ]
        read_only_fields = ["id", "status", "total", "created_at", "received_at"]

    def validate_lines(self, lines):
        return refuse_twice(lines)


class PurchaseOptionsSerializer(serializers.Serializer):
    suppliers = SupplierSerializer(many=True)
    ingredients = IngredientSerializer(many=True)


class PurchaseView(BranchAPIView):
    def rows(self):
        return (
            Purchase.objects.filter(branch=self.branch)
            .select_related("supplier", "branch")
            .prefetch_related("lines__ingredient")
        )

    def answer(self, purchase_id, code=status.HTTP_200_OK):
        return Response(PurchaseSerializer(self.rows().get(id=purchase_id)).data, status=code)


class PurchaseListView(PurchaseView):
    required_permissions = {"GET": P.PURCHASE_MANAGE, "POST": P.PURCHASE_MANAGE}

    @extend_schema(
        operation_id="purchase_list",
        parameters=[PageQuerySerializer],
        responses=list_of(PurchaseSerializer, paged=True),
    )
    def get(self, request, restaurant_id, branch_id):
        page, cursor = newest_first(self.rows(), request)
        results = PurchaseSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})

    @extend_schema(
        operation_id="purchase_add",
        request=PurchaseSerializer,
        responses={201: PurchaseSerializer},
    )
    def post(self, request, restaurant_id, branch_id):
        data = dict(validated(PurchaseSerializer, request.data))
        lines = data.pop("lines")
        purchase = services.save_purchase(
            Purchase(
                restaurant=self.access.restaurant,
                branch=self.branch,
                created_by=self.access.membership,
                **data,
            ),
            lines,
        )
        audit(self, Action.RECORD_ADDED, purchase, name=purchase.supplier.name)
        return self.answer(purchase.id, status.HTTP_201_CREATED)


class PurchaseOptionsView(BranchAPIView):
    """What a purchase can name, for people who may not manage suppliers or ingredients."""

    required_permissions = {"GET": P.PURCHASE_MANAGE}

    @extend_schema(operation_id="purchase_options", responses=PurchaseOptionsSerializer)
    def get(self, request, restaurant_id, branch_id):
        data = {
            "suppliers": Supplier.objects.filter(is_archived=False).order_by("name"),
            "ingredients": Ingredient.objects.filter(is_archived=False).order_by("name"),
        }
        return Response(PurchaseOptionsSerializer(data).data)


class _PurchaseStepView(PurchaseView):
    required_permissions = {"POST": P.PURCHASE_MANAGE}

    def locked(self, purchase_id):
        purchase = self.rows().select_for_update(of=("self",)).filter(id=purchase_id).first()
        if purchase is None:
            raise NotFound()
        return purchase


class PurchaseReceiveView(_PurchaseStepView):
    @extend_schema(operation_id="purchase_receive", request=None, responses=PurchaseSerializer)
    def post(self, request, restaurant_id, branch_id, purchase_id):
        services.receive(self.locked(purchase_id), request.user)
        return self.answer(purchase_id)


class PurchaseCancelView(_PurchaseStepView):
    @extend_schema(operation_id="purchase_cancel", request=None, responses=PurchaseSerializer)
    def post(self, request, restaurant_id, branch_id, purchase_id):
        services.cancel(self.locked(purchase_id))
        return self.answer(purchase_id)
