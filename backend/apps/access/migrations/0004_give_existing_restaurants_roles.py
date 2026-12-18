from django.db import migrations

from apps.access.permissions import create_default_roles
from apps.tenancy.context import tenant_context


def add_roles(apps, schema_editor):
    """Give existing restaurants the starting roles.

    Nobody can tell which role an existing assignment was meant to have, so those get an
    empty role: people keep their branches but no permissions, until an owner decides.
    """
    Restaurant = apps.get_model("tenancy", "Restaurant")
    Role = apps.get_model("access", "Role")
    RolePermission = apps.get_model("access", "RolePermission")
    BranchAssignment = apps.get_model("access", "BranchAssignment")
    for restaurant_id in list(Restaurant.objects.values_list("id", flat=True)):
        with tenant_context(restaurant_id):
            create_default_roles(Role, RolePermission, restaurant_id)
            without_role = BranchAssignment.objects.filter(role=None)
            if without_role.exists():
                role = Role.objects.create(
                    restaurant_id=restaurant_id, name="No permissions yet", tier="employee"
                )
                without_role.update(role=role)


class Migration(migrations.Migration):
    dependencies = [("access", "0003_roles_and_permissions")]

    # Undoing needs nothing here: undoing 0003 drops the role tables.
    operations = [migrations.RunPython(add_roles, migrations.RunPython.noop)]
