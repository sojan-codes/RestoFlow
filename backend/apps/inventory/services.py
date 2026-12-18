"""Stock. Every change goes through move(), which keeps the number and its history together."""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.access.permissions import Permission
from apps.core.errors import Conflict
from apps.notifications.services import notify

from .models import Purchase, PurchaseLine, RecipeLine, StockLevel, StockMovement

Reason = StockMovement.Reason


def lock_level(branch, ingredient_id):
    StockLevel.objects.get_or_create(
        restaurant_id=branch.restaurant_id, branch=branch, ingredient_id=ingredient_id
    )
    return (
        StockLevel.objects.select_for_update(of=("self",))
        .select_related("ingredient")
        .get(branch=branch, ingredient_id=ingredient_id)
    )


def move(branch, ingredient_id, change, reason, *, actor=None, level=None, **link):
    level = level or lock_level(branch, ingredient_id)
    before, level.quantity = level.quantity, level.quantity + change
    level.save()
    StockMovement.objects.create(
        restaurant_id=branch.restaurant_id,
        branch=branch,
        ingredient_id=ingredient_id,
        change=change,
        balance=level.quantity,
        reason=reason,
        actor=actor,
        **link,
    )
    limit = level.low_stock_at
    if limit is not None and before > limit >= level.quantity:  # Only when it crosses.
        notify(
            branch,
            Permission.STOCK_VIEW,
            "stock.low",
            ingredient=level.ingredient.name,
            left=f"{level.quantity.normalize():f} {level.ingredient.unit}",
            branch=branch.name,
        )
    return level


def use_for(branch, order_items, actor=None):
    """Take what these dishes need out of stock. Called when the kitchen starts on them."""
    order_items = list(order_items)
    per_item, per_option = defaultdict(list), defaultdict(list)
    for line in RecipeLine.objects.all():
        (per_item if line.item_id else per_option)[line.item_id or line.option_id].append(line)
    if not per_item and not per_option:
        return
    needs = []
    for row in order_items:
        used = defaultdict(Decimal)
        lines = list(per_item[row.item_id])
        for option in row.options.all():
            lines += per_option[option.option_id]
        for line in lines:
            used[line.ingredient_id] += line.quantity * row.quantity
        needs += [(ingredient, amount, row) for ingredient, amount in used.items()]
    # Always in the same order, so two orders started at once cannot block each other.
    for ingredient, amount, row in sorted(needs, key=lambda need: (need[0], need[2].id)):
        move(branch, ingredient, -amount, Reason.SALE, actor=actor, order_item=row)


def count(branch, ingredient_id, counted, *, note, actor):
    """Someone looked on the shelf. The difference becomes a movement."""
    level = lock_level(branch, ingredient_id)
    if counted != level.quantity:
        move(
            branch,
            ingredient_id,
            counted - level.quantity,
            Reason.COUNT,
            actor=actor,
            note=note,
            level=level,
        )


def waste(branch, ingredient_id, amount, *, note, actor):
    if not note:
        raise ValidationError({"note": ["Say what happened to it."]})
    move(branch, ingredient_id, -amount, Reason.WASTE, actor=actor, note=note)


def save_recipe(owner, lines):
    """Replace the recipe of a dish or a choice. `owner` is {"item": ...} or {"option": ...}."""
    RecipeLine.objects.filter(**owner).delete()
    target = next(iter(owner.values()))
    RecipeLine.objects.bulk_create(
        RecipeLine(
            restaurant_id=target.restaurant_id,
            ingredient=line["ingredient"],
            quantity=line["quantity"],
            **owner,
        )
        for line in lines
    )


# --- purchases -----------------------------------------------------------------------------


def save_purchase(purchase, lines):
    purchase.total = sum(
        (line["quantity"] * line["unit_cost"] for line in lines), Decimal(0)
    ).quantize(Decimal("0.01"), ROUND_HALF_UP)
    purchase.save()
    PurchaseLine.objects.bulk_create(
        PurchaseLine(
            restaurant_id=purchase.restaurant_id,
            branch_id=purchase.branch_id,
            purchase=purchase,
            **line,
        )
        for line in lines
    )
    return purchase


def _require_ordered(purchase):
    if purchase.status != Purchase.Status.ORDERED:
        raise Conflict(f"This purchase is already {purchase.status}.", code="wrong_status")


def receive(purchase, actor):
    """The goods are here: they go into stock, and the money counts as spent."""
    _require_ordered(purchase)
    now = timezone.now()
    purchase.status, purchase.received_at = Purchase.Status.RECEIVED, now
    purchase.business_day = purchase.branch.business_day(now)
    purchase.save()
    for line in purchase.lines.order_by("ingredient_id"):
        move(
            purchase.branch,
            line.ingredient_id,
            line.quantity,
            Reason.PURCHASE,
            actor=actor,
            purchase=purchase,
        )


def cancel(purchase):
    _require_ordered(purchase)
    purchase.status = Purchase.Status.CANCELLED
    purchase.save()
