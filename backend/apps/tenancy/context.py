"""Whose data the current database transaction may see: one restaurant's, one person's, or
the list of support tickets for someone of the platform.

PostgreSQL's row-level security policies read the settings made here. This module is the
only place that may set them.
"""

from contextlib import contextmanager
from uuid import UUID

from django.db import DEFAULT_DB_ALIAS, connections, transaction

# Kept on the connection object because the PostgreSQL setting also belongs to exactly one
# connection. A context variable could be copied to a thread that uses another connection.
_ATTRIBUTE = "_data_scope"

RESTAURANT = "app.restaurant_id"
USER = "app.user_id"
PLATFORM = "app.platform_user_id"


class TenantContextError(RuntimeError):
    """Tenant data was used without a scope, or with two at once."""


def _set_database_setting(connection, name, value):
    with connection.cursor() as cursor:
        # "true" limits the setting to the current transaction.
        cursor.execute("SELECT set_config(%s, %s, true)", [name, value])


@contextmanager
def _scope(name, value):
    scope = (name, UUID(str(value)))
    connection = connections[DEFAULT_DB_ALIAS]
    active = getattr(connection, _ATTRIBUTE, None)

    if active is not None:
        if active != scope:
            raise TenantContextError("Already working for another restaurant or person.")
        with transaction.atomic():
            yield
        return

    inside_outer_transaction = connection.in_atomic_block
    with transaction.atomic():
        _set_database_setting(connection, name, str(scope[1]))
        setattr(connection, _ATTRIBUTE, scope)
        try:
            yield
        finally:
            setattr(connection, _ATTRIBUTE, None)
        # A commit or rollback clears the setting. Releasing a savepoint does not, so
        # without this the rest of an outer transaction would keep access.
        if inside_outer_transaction and not connection.needs_rollback:
            _set_database_setting(connection, name, "")


def tenant_context(restaurant_id):
    """Run a block, in a transaction, as one restaurant.

    Nesting the same restaurant is allowed and creates a savepoint. Switching to anything
    else inside the block is refused.
    """
    return _scope(RESTAURANT, restaurant_id)


def user_context(user_id):
    """Run a block in which one person's own memberships, at any restaurant, can be read.

    It gives access to nothing else and cannot be combined with tenant_context().
    """
    return _scope(USER, user_id)


def platform_context(user_id):
    """Run a block in which someone of the platform can list every restaurant's tickets.

    PostgreSQL checks that they are active platform staff. It opens no other table and cannot
    be combined with tenant_context().
    """
    return _scope(PLATFORM, user_id)


def current_restaurant_id():
    name, value = getattr(connections[DEFAULT_DB_ALIAS], _ATTRIBUTE, None) or (None, None)
    if name != RESTAURANT:
        raise TenantContextError("Tenant data can only be used inside tenant_context().")
    return value
