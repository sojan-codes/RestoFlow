"""Refuses database roles for which PostgreSQL silently ignores row-level security."""

from django.core.exceptions import ImproperlyConfigured


def role_bypasses_rls(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")
        return cursor.fetchone()[0]


def refuse_unsafe_role(sender, connection, **kwargs):
    """Runs on every new connection, so no way of starting the app can skip it."""
    if role_bypasses_rls(connection):
        # Close it first, or Django would keep using the connection after this error.
        connection.close()
        raise ImproperlyConfigured(
            "The database role is a superuser or has BYPASSRLS, so restaurants would not be "
            "isolated from each other. Use an ordinary role in DATABASE_URL."
        )
