"""Migration operations that protect tenant tables.

Put them in the same migration that creates the table, so it never exists unprotected.
tests/test_tenant_schema.py fails if a tenant table lacks either one.
"""

from django.db.migrations.operations.base import Operation

CURRENT_RESTAURANT = "NULLIF(current_setting('app.restaurant_id', true), '')::uuid"
# NULLIF: after a transaction PostgreSQL resets the setting to '', which is not a valid uuid.


class _TableOperation(Operation):
    reduces_to_sql = True
    reversible = True

    def state_forwards(self, app_label, state):
        pass  # These change only the database, not Django's picture of the models.

    def _run(self, schema_editor, state, app_label, build_sql):
        model = state.apps.get_model(app_label, self.model_name)
        if self.allow_migrate_model(schema_editor.connection.alias, model):
            schema_editor.execute(build_sql(model, schema_editor.quote_name), params=None)


class EnableTenantIsolation(_TableOperation):
    """Only rows of the current restaurant can be read or written."""

    def __init__(self, model_name):
        self.model_name = model_name

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        def sql(model, quote):
            table = quote(model._meta.db_table)
            match = f"restaurant_id = {CURRENT_RESTAURANT}"
            # FORCE applies the policy to the table's owner too.
            return (
                f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;"
                f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;"
                f"CREATE POLICY tenant ON {table} USING ({match}) WITH CHECK ({match})"
            )

        self._run(schema_editor, to_state, app_label, sql)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        def sql(model, quote):
            table = quote(model._meta.db_table)
            return (
                f"DROP POLICY tenant ON {table};"
                f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;"
                f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY"
            )

        self._run(schema_editor, from_state, app_label, sql)

    def describe(self):
        return f"Isolate {self.model_name} by restaurant"


class AddTenantForeignKey(_TableOperation):
    """A foreign key that also requires both rows to belong to the same restaurant.

    Row-level security does not cover this: PostgreSQL ignores it when checking foreign
    keys. Declare the model field with db_constraint=False, since this replaces it.

    With same_branch, both rows must also belong to the same branch.
    """

    def __init__(self, model_name, field_name, same_branch=False):
        self.model_name = model_name
        self.field_name = field_name
        self.same_branch = same_branch

    def _parts(self, model):
        field = model._meta.get_field(self.field_name)
        return field, f"{model._meta.db_table}_{field.column}_tenant_fk"

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        def sql(model, quote):
            field, name = self._parts(model)
            scope = "restaurant_id, branch_id" if self.same_branch else "restaurant_id"
            return (
                f"ALTER TABLE {quote(model._meta.db_table)} ADD CONSTRAINT {quote(name)} "
                f"FOREIGN KEY ({scope}, {quote(field.column)}) "
                f"REFERENCES {quote(field.related_model._meta.db_table)} ({scope}, id)"
            )

        self._run(schema_editor, to_state, app_label, sql)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        def sql(model, quote):
            _, name = self._parts(model)
            return f"ALTER TABLE {quote(model._meta.db_table)} DROP CONSTRAINT {quote(name)}"

        self._run(schema_editor, from_state, app_label, sql)

    def describe(self):
        place = "branch" if self.same_branch else "restaurant"
        return f"Keep {self.model_name}.{self.field_name} within one {place}"


class AppendOnly(_TableOperation):
    """Rows can be added, but never changed or deleted. For ledgers and histories.

    Emptying the whole table stays possible for its owner, which the app is not in production.
    """

    def __init__(self, model_name):
        self.model_name = model_name

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        def sql(model, quote):
            table = quote(model._meta.db_table)
            function = quote(f"{model._meta.db_table}_refuse")
            return (
                f"CREATE FUNCTION {function}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
                f"RAISE EXCEPTION '{model._meta.db_table} is append-only' "
                f"USING ERRCODE = 'insufficient_privilege'; END $$;"
                f"CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON {table} "
                f"FOR EACH ROW EXECUTE FUNCTION {function}()"
            )

        self._run(schema_editor, to_state, app_label, sql)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        def sql(model, quote):
            table = quote(model._meta.db_table)
            function = quote(f"{model._meta.db_table}_refuse")
            return f"DROP TRIGGER append_only ON {table}; DROP FUNCTION {function}()"

        self._run(schema_editor, from_state, app_label, sql)

    def describe(self):
        return f"Refuse changes to existing rows of {self.model_name}"


def protections(migration, get_model):
    """The operations above that a new migration needs. Used by our makemigrations."""
    from .models import BranchModel, TenantModel

    enable, link = [], []

    def add_link(model, field):
        target = field.remote_field and field.related_model
        if not target or not issubclass(target, TenantModel):
            return
        same_branch = (
            issubclass(model, BranchModel)
            and issubclass(target, BranchModel)
            and field.name not in model.may_cross_branches
        )
        extra = {"same_branch": True} if same_branch else {}
        link.append(AddTenantForeignKey(model.__name__, field.name, **extra))

    for operation in migration.operations:
        name = type(operation).__name__
        if name == "CreateModel":
            model = get_model(migration.app_label, operation.name)
            if issubclass(model, TenantModel):
                enable.append(EnableTenantIsolation(operation.name))
                if model.append_only:
                    enable.append(AppendOnly(operation.name))
                for field_name, _ in operation.fields:
                    add_link(model, model._meta.get_field(field_name))
        elif name == "AddField":
            model = get_model(migration.app_label, operation.model_name)
            if issubclass(model, TenantModel):
                add_link(model, model._meta.get_field(operation.name))
    return enable + link
