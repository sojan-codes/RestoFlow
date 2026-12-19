import uuid

from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Plan, Restaurant

from .models import Membership, Role, RolePermission
from .permissions import create_default_roles


def create_restaurant(*, name, slug, owner=None, branch_name="Main branch"):
    """Create a restaurant with its first branch, starting roles and owner, or nothing.

    Without an owner, nobody can enter it until ownership.invite_first_owner() is accepted.
    """
    plan = Plan.objects.filter(is_default=True).first()
    restaurant = Restaurant(id=uuid.uuid7(), name=name, slug=slug, plan=plan)
    with tenant_context(restaurant.id):
        restaurant.save(force_insert=True)
        Branch.objects.create(restaurant=restaurant, name=branch_name)
        if owner:
            Membership.objects.create(restaurant=restaurant, user=owner, is_owner=True)
        create_default_roles(Role, RolePermission, restaurant.id)
    return restaurant
