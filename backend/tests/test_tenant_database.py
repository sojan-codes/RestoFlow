"""Attacks on PostgreSQL directly, skipping every check in the application."""

import uuid

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError, IntegrityError, connection, transaction

from apps.access.models import BranchAssignment, Membership
from apps.access.services import create_restaurant
from apps.tenancy import role_guard
from apps.tenancy.context import TenantContextError, tenant_context, user_context
from apps.tenancy.models import Branch, Restaurant

TENANT_TABLES = [
    "tenancy_branch",
    "access_membership",
    "access_branchassignment",
    "access_role",
    "access_rolepermission",
]
RLS_ERROR = "violates row-level security policy"


def run(sql, params=()):
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall() if cursor.description else cursor.rowcount


@pytest.mark.parametrize("table", TENANT_TABLES)
class TestEveryTable:
    def test_read_without_filter_returns_only_own_rows(self, a, b, table):
        with tenant_context(a.id):
            assert run(f"SELECT DISTINCT restaurant_id FROM {table}") == [(a.id,)]

    def test_asking_for_the_other_restaurant_returns_nothing(self, a, b, table):
        with tenant_context(a.id):
            assert run(f"SELECT * FROM {table} WHERE restaurant_id = %s", [b.id]) == []

    def test_no_restaurant_set_means_no_rows_and_no_changes(self, a, table):
        assert run(f"SELECT * FROM {table}") == []
        assert run(f"DELETE FROM {table}") == 0

    def test_update_and_delete_cannot_reach_the_other_restaurant(self, a, b, table):
        where = "WHERE restaurant_id = %s"
        with tenant_context(a.id):
            assert run(f"UPDATE {table} SET id = id {where}", [b.id]) == 0
            assert run(f"DELETE FROM {table} {where}", [b.id]) == 0

    def test_rows_cannot_be_moved_to_the_other_restaurant(self, a, b, table):
        with tenant_context(a.id), pytest.raises(DatabaseError, match=RLS_ERROR):
            run(f"UPDATE {table} SET restaurant_id = %s", [b.id])


def test_insert_for_the_other_restaurant_is_refused(a, b):
    with tenant_context(a.id), pytest.raises(DatabaseError, match=RLS_ERROR):
        with transaction.atomic():
            Branch.objects.create(restaurant=b.restaurant, name="planted")
    with pytest.raises(DatabaseError, match=RLS_ERROR), transaction.atomic():
        Branch(restaurant=a.restaurant, name="no context").save(force_insert=True)


def test_object_loaded_earlier_cannot_be_saved_under_another_restaurant(a, b):
    b.main.name = "changed by a"
    with tenant_context(a.id), pytest.raises(DatabaseError), transaction.atomic():
        b.main.save()
    with tenant_context(b.id):
        assert Branch.objects.get(id=b.main.id).name == "b main"


@pytest.mark.parametrize("field", ["branch", "membership", "role"])
def test_link_to_the_other_restaurants_row_is_refused(a, b, field):
    """Row-level security alone allows this; the composite foreign key does not."""
    own = {"branch": a.second, "membership": a.waiter_membership, "role": a.roles["Chef"]}
    foreign = {"branch": b.second, "membership": b.waiter_membership, "role": b.roles["Chef"]}
    with tenant_context(a.id):
        with pytest.raises(IntegrityError, match="tenant_fk"), transaction.atomic():
            BranchAssignment.objects.create(
                restaurant=a.restaurant, **(own | {field: foreign[field]})
            )
        # The same insert with only own rows works, so the refusal above is about tenancy.
        BranchAssignment.objects.create(restaurant=a.restaurant, **own)


def test_restaurant_row_can_only_be_changed_as_that_restaurant(a, b):
    change = "UPDATE tenancy_restaurant SET name = 'x'"
    assert run(change) == 0
    with tenant_context(a.id):
        assert run(change) == 1
    b.restaurant.refresh_from_db()
    assert b.restaurant.name == "Restaurant b"


def test_restaurant_cannot_be_created_for_another_context(a):
    with tenant_context(a.id), pytest.raises(DatabaseError, match=RLS_ERROR):
        run(
            "INSERT INTO tenancy_restaurant (id, name, slug, status, currency, created_at,"
            " updated_at) VALUES (%s, 'x', 'x', 'active', 'NPR', now(), now())",
            [uuid.uuid7()],
        )


def test_restaurant_records_cannot_be_deleted(a):
    with tenant_context(a.id):
        assert run("DELETE FROM tenancy_restaurant") == 0
    assert Restaurant.objects.filter(id=a.id).exists()


def test_creating_a_restaurant_is_all_or_nothing(a):
    with pytest.raises(DatabaseError), transaction.atomic():
        # The name is too long for a branch, so the second of three inserts fails.
        create_restaurant(name="New", slug="new", owner=a.owner, branch_name="x" * 151)
    assert not Restaurant.objects.filter(slug="new").exists()


def test_new_restaurant_uses_nepal_defaults(a):
    assert (a.restaurant.currency, a.main.timezone) == ("NPR", "Asia/Kathmandu")


@pytest.mark.django_db(transaction=True)
def test_role_that_skips_row_level_security_is_refused(monkeypatch):
    connection.ensure_connection()
    assert role_guard.role_bypasses_rls(connection) is False
    connection.close()
    with monkeypatch.context() as patch:
        patch.setattr(role_guard, "role_bypasses_rls", lambda connection: True)
        for _ in range(2):  # The second try must not find the first connection still open.
            with pytest.raises(ImproperlyConfigured):
                connection.cursor()
    connection.ensure_connection()


class TestOwnMemberships:
    """The one policy that looks across restaurants must show only a person's own rows."""

    LIST = "SELECT restaurant_id, user_id FROM access_membership"

    @pytest.fixture(autouse=True)
    def work_at_both(self, a, b):
        with tenant_context(b.id):
            Membership.objects.create(restaurant=b.restaurant, user=a.owner)

    def test_shows_own_rows_and_nothing_else(self, a, b):
        with user_context(a.owner.id):
            assert set(run(self.LIST)) == {(a.id, a.owner.id), (b.id, a.owner.id)}
            assert run("SELECT * FROM tenancy_branch") == []
            assert run("SELECT * FROM access_branchassignment") == []
            with pytest.raises(TenantContextError):
                Branch.objects.all()
        assert run(self.LIST) == []

    def test_is_read_only(self, a):
        with user_context(a.waiter.id):
            assert run("UPDATE access_membership SET is_owner = true") == 0
            assert run("DELETE FROM access_membership") == 0
            with pytest.raises(DatabaseError, match=RLS_ERROR):
                Membership(restaurant=a.restaurant, user=a.owner).save(force_insert=True)

    def test_contexts_cannot_be_combined(self, a):
        for outer, inner in [
            (tenant_context(a.id), user_context(a.owner.id)),
            (user_context(a.owner.id), tenant_context(a.id)),
            (user_context(a.owner.id), user_context(a.waiter.id)),
        ]:
            with outer, pytest.raises(TenantContextError), inner:
                pass

    def test_policy_is_off_inside_a_restaurant_even_if_both_are_set(self, a):
        """Checks PostgreSQL alone, as if the rule above had been bypassed."""
        with tenant_context(a.id):
            run("SELECT set_config('app.user_id', %s, true)", [str(a.owner.id)])
            assert {row[0] for row in run(self.LIST)} == {a.id}
