from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Prefetch
from rest_framework.exceptions import ValidationError

from .models import BranchMenuItem, MenuItem, Option, OptionGroup


def items_with_options():
    return (
        MenuItem.objects.filter(is_archived=False, category__is_archived=False)
        .select_related("category")
        .prefetch_related(
            Prefetch("option_groups", OptionGroup.objects.order_by("position", "id")),
            Prefetch("option_groups__options", Option.objects.order_by("position", "id")),
        )
        .order_by("category__position", "category__name", "position", "name")
    )


@dataclass(frozen=True)
class Offer:
    """A dish as one branch sells it now."""

    item: MenuItem
    price: Decimal
    is_available: bool
    price_override: Decimal | None = None


def offers(branch, items=None):
    """What the branch sells, in the order of the menu, including what is sold out."""
    items = items_with_options() if items is None else items
    here = {row.item_id: row for row in BranchMenuItem.objects.filter(branch=branch)}
    for item in items:
        row = here.get(item.id)
        override = row.price_override if row else None
        yield Offer(
            item=item,
            price=item.price if override is None else override,
            is_available=row.is_available if row else True,
            price_override=override,
        )


def save_options(item, groups):
    """Make the item's choices match `groups`. Those that keep their ID stay the same row."""
    kept_groups = []
    existing = {group.id: group for group in item.option_groups.all()}
    for position, data in enumerate(groups):
        group = existing.get(data.get("id")) or OptionGroup(
            restaurant_id=item.restaurant_id, item=item
        )
        group.name, group.position = data["name"], position
        group.min_choices, group.max_choices = data["min_choices"], data["max_choices"]
        group.save()
        kept_groups.append(group.id)

        kept = []
        options = {option.id: option for option in group.options.all()}
        for order, entry in enumerate(data["options"]):
            option = options.get(entry.get("id")) or Option(
                restaurant_id=item.restaurant_id, group=group
            )
            option.name, option.price_change = entry["name"], entry["price_change"]
            option.position = order
            option.save()
            kept.append(option.id)
        group.options.exclude(id__in=kept).delete()
    item.option_groups.exclude(id__in=kept_groups).delete()


def choose_options(item, option_ids):
    """Check a guest's choices against the dish, and return them in the order of the menu."""
    wanted = set(option_ids)
    chosen = []
    for group in item.option_groups.all():
        picked = [option for option in group.options.all() if option.id in wanted]
        if not group.min_choices <= len(picked) <= group.max_choices:
            raise ValidationError({"options": [f"{item.name}: check your choice of {group.name}."]})
        chosen += picked
    if len(chosen) != len(wanted) or len(option_ids) != len(wanted):
        raise ValidationError({"options": [f"{item.name}: a choice does not exist any more."]})
    return chosen
