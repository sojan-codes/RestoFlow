from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.db import connection

from apps.access.models import BranchAssignment, Membership
from apps.access.services import create_restaurant
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch


def make_user(name):
    return get_user_model().objects.create_user(email=f"{name}@example.com", full_name=name)


def make_restaurant(key):
    """A restaurant with two branches, an owner, and three kinds of employee."""
    owner = make_user(f"owner-{key}")
    restaurant = create_restaurant(
        name=f"Restaurant {key}", slug=f"restaurant-{key}", owner=owner, branch_name=f"{key} main"
    )
    result = SimpleNamespace(restaurant=restaurant, id=restaurant.id, owner=owner)
    with tenant_context(restaurant.id):
        result.main = Branch.objects.get()
        result.second = Branch.objects.create(restaurant=restaurant, name=f"{key} second")
        for role, branches in {
            "waiter": [result.main],  # One branch only.
            "floater": [None],  # Every branch.
            "unassigned": [],  # A member, but of no branch.
        }.items():
            user = make_user(f"{role}-{key}")
            membership = Membership.objects.create(restaurant=restaurant, user=user)
            for branch in branches:
                BranchAssignment.objects.create(
                    restaurant=restaurant, membership=membership, branch=branch
                )
            setattr(result, role, user)
            setattr(result, f"{role}_membership", membership)
    return result


@pytest.fixture
def a(db):
    return make_restaurant("a")


@pytest.fixture
def b(db):
    return make_restaurant("b")


def database_setting():
    """The restaurant PostgreSQL itself believes is current, or '' for none."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT COALESCE(current_setting('app.restaurant_id', true), '')")
        return cursor.fetchone()[0]
