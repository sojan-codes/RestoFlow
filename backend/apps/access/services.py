import uuid

from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Restaurant

from .models import Membership


def create_restaurant(*, name, slug, owner, branch_name="Main branch"):
    """Create a restaurant with its first branch and its owner, all or nothing."""
    restaurant = Restaurant(id=uuid.uuid7(), name=name, slug=slug)
    with tenant_context(restaurant.id):
        restaurant.save(force_insert=True)
        Branch.objects.create(restaurant=restaurant, name=branch_name)
        Membership.objects.create(restaurant=restaurant, user=owner, is_owner=True)
    return restaurant
