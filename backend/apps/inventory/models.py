from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

from apps.access.models import Membership
from apps.menu.models import MenuItem, Option
from apps.orders.models import OrderItem
from apps.tenancy.models import BranchModel, TenantModel


def stock_amount(**options):
    return models.DecimalField(max_digits=12, decimal_places=3, **options)


class Ingredient(TenantModel):
    class Unit(models.TextChoices):
        GRAM = "g"
        KILOGRAM = "kg"
        MILLILITRE = "ml"
        LITRE = "l"
        PIECE = "piece"

    name = models.CharField(max_length=100)
    unit = models.CharField(max_length=10, choices=Unit.choices)
    is_archived = models.BooleanField(default=False)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                "restaurant",
                Lower("name"),
                condition=models.Q(is_archived=False),
                name="ingredient_name_unique",
            ),
        ]


class RecipeLine(TenantModel):
    """What one portion of a dish, or one choice such as extra cheese, uses up."""

    item = models.ForeignKey(
        MenuItem, on_delete=models.CASCADE, related_name="recipe", null=True, db_constraint=False
    )
    option = models.ForeignKey(
        Option, on_delete=models.CASCADE, related_name="recipe", null=True, db_constraint=False
    )
    ingredient = models.ForeignKey(
        Ingredient, on_delete=models.PROTECT, related_name="+", db_constraint=False
    )
    quantity = stock_amount()

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(item__isnull=False, option__isnull=True)
                | models.Q(item__isnull=True, option__isnull=False),
                name="recipe_for_one_thing",
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0), name="recipe_quantity_valid"
            ),
            models.UniqueConstraint(fields=["item", "ingredient"], name="recipe_item_once"),
            models.UniqueConstraint(fields=["option", "ingredient"], name="recipe_option_once"),
        ]


class StockLevel(BranchModel):
    """How much there is now. Changed only together with a movement, see services.move().

    It can go below zero: the kitchen never waits for someone to correct a number.
    """

    ingredient = models.ForeignKey(
        Ingredient, on_delete=models.PROTECT, related_name="levels", db_constraint=False
    )
    quantity = stock_amount(default=0)
    low_stock_at = stock_amount(null=True)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(fields=["branch", "ingredient"], name="stock_level_once"),
        ]


class Supplier(TenantModel):
    name = models.CharField(max_length=150)
    contact_name = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    note = models.TextField(max_length=1000, blank=True)
    is_archived = models.BooleanField(default=False)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                "restaurant",
                Lower("name"),
                condition=models.Q(is_archived=False),
                name="supplier_name_unique",
            ),
        ]


class Purchase(BranchModel):
    class Status(models.TextChoices):
        ORDERED = "ordered"
        RECEIVED = "received"
        CANCELLED = "cancelled"

    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="purchases", db_constraint=False
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ORDERED)
    reference = models.CharField(max_length=60, blank=True)  # Of the supplier's invoice.
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", db_constraint=False
    )
    created_at = models.DateTimeField(auto_now_add=True)
    received_at = models.DateTimeField(null=True)
    business_day = models.DateField(null=True)  # On which it counts as spending.

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(status__in=["ordered", "received", "cancelled"]),
                name="purchase_status_valid",
            ),
        ]


class PurchaseLine(BranchModel):
    purchase = models.ForeignKey(
        Purchase, on_delete=models.CASCADE, related_name="lines", db_constraint=False
    )
    ingredient = models.ForeignKey(
        Ingredient, on_delete=models.PROTECT, related_name="+", db_constraint=False
    )
    quantity = stock_amount()
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(fields=["purchase", "ingredient"], name="purchase_line_once"),
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0, unit_cost__gte=0), name="purchase_line_valid"
            ),
        ]


class StockMovement(BranchModel):
    """Every change of stock, with its reason. Mistakes are corrected by another one."""

    append_only = True

    class Reason(models.TextChoices):
        PURCHASE = "purchase"
        SALE = "sale"
        WASTE = "waste"
        COUNT = "count"  # Someone counted, and this is the difference.

    ingredient = models.ForeignKey(
        Ingredient, on_delete=models.PROTECT, related_name="+", db_constraint=False
    )
    change = stock_amount()
    balance = stock_amount()
    reason = models.CharField(max_length=10, choices=Reason.choices)
    order_item = models.ForeignKey(
        OrderItem, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    purchase = models.ForeignKey(
        Purchase, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    note = models.CharField(max_length=200, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        related_name="+",
        null=True,
        db_constraint=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)
