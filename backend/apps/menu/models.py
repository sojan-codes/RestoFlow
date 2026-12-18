from django.db import models
from django.db.models.functions import Lower

from apps.tenancy.models import BranchModel, TenantModel


class MenuCategory(TenantModel):
    name = models.CharField(max_length=100)
    position = models.PositiveSmallIntegerField(default=0)
    is_archived = models.BooleanField(default=False)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                "restaurant",
                Lower("name"),
                condition=models.Q(is_archived=False),
                name="menu_category_name_unique",
            ),
        ]


class MenuItem(TenantModel):
    """A dish or drink. Orders copy its name and price, so changing it never changes them."""

    category = models.ForeignKey(
        MenuCategory, on_delete=models.PROTECT, related_name="items", db_constraint=False
    )
    name = models.CharField(max_length=150)
    description = models.TextField(max_length=1000, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    image = models.CharField(max_length=120, blank=True)  # A path in the public storage.
    position = models.PositiveSmallIntegerField(default=0)
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                "restaurant",
                Lower("name"),
                condition=models.Q(is_archived=False),
                name="menu_item_name_unique",
            ),
            models.CheckConstraint(condition=models.Q(price__gte=0), name="menu_item_price_valid"),
        ]


class OptionGroup(TenantModel):
    """A choice a guest makes about a dish, such as its size."""

    item = models.ForeignKey(
        MenuItem, on_delete=models.CASCADE, related_name="option_groups", db_constraint=False
    )
    name = models.CharField(max_length=100)
    min_choices = models.PositiveSmallIntegerField(default=0)
    max_choices = models.PositiveSmallIntegerField(default=1)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(max_choices__gte=1)
                & models.Q(min_choices__lte=models.F("max_choices")),
                name="option_group_limits_valid",
            ),
        ]


class Option(TenantModel):
    group = models.ForeignKey(
        OptionGroup, on_delete=models.CASCADE, related_name="options", db_constraint=False
    )
    name = models.CharField(max_length=100)
    price_change = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    position = models.PositiveSmallIntegerField(default=0)


class BranchMenuItem(BranchModel):
    """Where a branch differs from the restaurant's menu. Without a row, it does not."""

    item = models.ForeignKey(
        MenuItem, on_delete=models.CASCADE, related_name="at_branches", db_constraint=False
    )
    is_available = models.BooleanField(default=True)
    price_override = models.DecimalField(max_digits=12, decimal_places=2, null=True)

    class Meta(BranchModel.Meta):
        constraints = [
            *BranchModel.Meta.constraints,
            models.UniqueConstraint(fields=["branch", "item"], name="branch_menu_item_once"),
            models.CheckConstraint(
                condition=models.Q(price_override__isnull=True) | models.Q(price_override__gte=0),
                name="branch_price_valid",
            ),
        ]
