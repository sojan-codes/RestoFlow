from django.apps import apps
from django.core.management.commands import makemigrations

from apps.tenancy.operations import protections


class Command(makemigrations.Command):
    """Django's command, which also adds the protection that new tenant tables need."""

    def write_migration_files(self, changes, *args, **kwargs):
        for migrations in changes.values():
            for migration in migrations:
                migration.operations += protections(migration, apps.get_model)
        super().write_migration_files(changes, *args, **kwargs)
