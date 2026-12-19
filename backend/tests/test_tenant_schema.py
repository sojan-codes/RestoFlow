"""Inspects the real database, so a new tenant table cannot be added unprotected."""

import pytest
from django.apps import apps
from django.core.management import call_command
from django.db import connection

from apps.tenancy.models import BranchModel, Restaurant, TenantManager, TenantModel

POLICY = (
    "(restaurant_id = (NULLIF(current_setting('app.restaurant_id'::text, true), ''::text))::uuid)"
)

TENANT_POLICY = ("ALL", "PERMISSIVE", "{public}", POLICY, POLICY)
# Policies add up, so each extra one is a security decision and must be listed here.
EXTRA_POLICIES = {
    "access_membership": [
        (
            "SELECT",
            "PERMISSIVE",
            "{public}",
            "((NULLIF(current_setting('app.restaurant_id'::text, true), ''::text) IS NULL) AND "
            "(user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid))",
            None,
        )
    ],
    # Platform staff list the support tickets of every restaurant, and nothing else.
    "support_supportticket": [
        (
            "SELECT",
            "PERMISSIVE",
            "{public}",
            "((NULLIF(current_setting('app.restaurant_id'::text, true), ''::text) IS NULL) AND "
            "(EXISTS ( SELECT 1\n   FROM platform_admin_platformstaff staff\n  WHERE "
            "(staff.is_active AND (staff.user_id = "
            "(NULLIF(current_setting('app.platform_user_id'::text, true), ''::text))::uuid)))))",
            None,
        )
    ],
    "orders_customer": [
        (
            "SELECT",
            "PERMISSIVE",
            "{public}",
            "((NULLIF(current_setting('app.restaurant_id'::text, true), ''::text) IS NULL) AND "
            "(user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid))",
            None,
        )
    ],
}


def query(sql, params=None):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def tenant_tables():
    """Every table with a restaurant_id column, with its PostgreSQL object ID.

    Except the audit log, which also holds platform events and so follows different rules.
    tests/test_audit_log.py checks those.
    """
    return dict(
        query(
            "SELECT c.relname, c.oid FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid"
            " WHERE a.attname = 'restaurant_id' AND NOT a.attisdropped AND c.relkind IN ('r', 'p')"
            " AND c.relnamespace = 'public'::regnamespace AND c.relname <> 'audit_auditlog'"
        )
    )


def protection_problems():
    tables = tenant_tables()
    problems = []
    for table, oid in tables.items():
        [(enabled, forced, required)] = query(
            "SELECT c.relrowsecurity, c.relforcerowsecurity, a.attnotnull FROM pg_class c"
            " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'restaurant_id'"
            " WHERE c.oid = %s",
            [oid],
        )
        if not (enabled and forced):
            problems.append(f"{table}: row-level security is not enabled and forced")
        if not required:
            problems.append(f"{table}: restaurant_id can be empty")
        policies = query(
            "SELECT cmd, permissive, roles::text, qual, with_check FROM pg_policies"
            " WHERE schemaname = 'public' AND tablename = %s ORDER BY cmd",
            [table],
        )
        if policies != [TENANT_POLICY, *EXTRA_POLICIES.get(table, [])]:
            problems.append(f"{table}: unexpected policies {policies}")

    foreign_keys = query(
        "SELECT conrelid::regclass::text, confrelid::regclass::text,"
        " ARRAY(SELECT attname::text FROM unnest(conkey) WITH ORDINALITY k(n, i)"
        "   JOIN pg_attribute ON attrelid = conrelid AND attnum = n ORDER BY i),"
        " ARRAY(SELECT attname::text FROM unnest(confkey) WITH ORDINALITY k(n, i)"
        "   JOIN pg_attribute ON attrelid = confrelid AND attnum = n ORDER BY i)"
        " FROM pg_constraint WHERE contype = 'f'"
    )
    protected = set()
    for source, target, columns, target_columns in foreign_keys:
        if source in tables and target in tables:
            if ("restaurant_id", "restaurant_id") in zip(columns, target_columns, strict=True):
                protected.update((source, column) for column in columns)
            else:
                problems.append(f"{source}: {columns} can point at another restaurant's {target}")

    # Links declared in Django must really exist in the database.
    for model in apps.get_models():
        table = model._meta.db_table
        for field in model._meta.concrete_fields:
            target = field.related_model
            if table in tables and target and target._meta.db_table in tables:
                if (table, field.column) not in protected:
                    problems.append(f"{table}: {field.column} has no composite foreign key")
    return problems


@pytest.mark.django_db
def test_every_tenant_table_is_protected():
    expected = {
        "tenancy_branch",
        "access_membership",
        "access_branchassignment",
        "access_role",
        "access_rolepermission",
        "access_permissionoverride",
    }
    assert expected <= set(tenant_tables())
    assert protection_problems() == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    "sql",
    [
        "CREATE TABLE forgotten (id uuid PRIMARY KEY, restaurant_id uuid NOT NULL)",
        "ALTER TABLE tenancy_branch NO FORCE ROW LEVEL SECURITY",
        "CREATE POLICY extra ON tenancy_branch FOR SELECT USING (true)",
        "ALTER TABLE access_branchassignment DROP CONSTRAINT"
        " access_branchassignment_branch_id_tenant_fk",
        "ALTER TABLE access_branchassignment ADD FOREIGN KEY (branch_id)"
        " REFERENCES tenancy_branch (id)",
    ],
)
def test_the_inspection_notices_missing_protection(sql):
    with connection.cursor() as cursor:
        cursor.execute(sql)
    assert protection_problems() != []


@pytest.mark.django_db
def test_links_between_records_of_a_branch_stay_within_it():
    """Unless the model says that a link may cross branches."""
    for model in apps.get_models():
        if not issubclass(model, BranchModel):
            continue
        for field in model._meta.concrete_fields:
            target = field.related_model
            if target and issubclass(target, BranchModel):
                if field.name in model.may_cross_branches:
                    continue
                found = query(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE contype = 'f'"
                    " AND conrelid = %s::regclass AND confrelid = %s::regclass",
                    [model._meta.db_table, target._meta.db_table],
                )
                wanted = f"FOREIGN KEY (restaurant_id, branch_id, {field.column})"
                assert any(d.startswith(wanted) for (d,) in found), (model, field.name)


def test_every_model_linked_to_a_restaurant_is_a_tenant_model():
    for model in apps.get_models():
        if any(f.related_model is Restaurant for f in model._meta.concrete_fields):
            assert issubclass(model, TenantModel), model
            assert isinstance(model._default_manager, TenantManager), model


@pytest.mark.django_db(transaction=True)
def test_migrations_can_be_undone_and_reapplied():
    def policies():
        return set(
            query(
                "SELECT tablename, policyname, cmd FROM pg_policies"
                " WHERE tablename <> 'audit_auditlog'"
            )
        )

    before = policies()
    assert before
    try:
        tenant_apps = {m._meta.app_label for m in apps.get_models() if issubclass(m, TenantModel)}
        for app in tenant_apps - {"tenancy"}:
            call_command("migrate", app, "zero", verbosity=0)
        assert set(tenant_tables()) == {"tenancy_branch", "tenancy_restaurantprofile"}
        call_command("migrate", "tenancy", "zero", verbosity=0)
        assert tenant_tables() == {}
        assert policies() == set()
    finally:
        call_command("migrate", verbosity=0)
    assert policies() == before
    assert protection_problems() == []
