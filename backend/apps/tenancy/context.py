"""Which restaurant the current database transaction is working for.

PostgreSQL's row-level security policies read the setting made here. This module is the
only place that may set it.
"""

from contextlib import contextmanager
from uuid import UUID

from django.db import DEFAULT_DB_ALIAS, connections, transaction

# Kept on the connection object because the PostgreSQL setting also belongs to exactly one
# connection. A context variable could be copied to a thread that uses another connection.
_ATTRIBUTE = "_tenant_restaurant_id"


class TenantContextError(RuntimeError):
    """Tenant data was used without a restaurant, or with two at once."""


def _set_database_setting(connection, value):
    with connection.cursor() as cursor:
        # "true" limits the setting to the current transaction.
        cursor.execute("SELECT set_config('app.restaurant_id', %s, true)", [value])


@contextmanager
def tenant_context(restaurant_id):
    """Run a block, in a transaction, as one restaurant.

    Nesting the same restaurant is allowed and creates a savepoint. Switching to another
    restaurant inside the block is refused.
    """
    restaurant_id = UUID(str(restaurant_id))
    connection = connections[DEFAULT_DB_ALIAS]
    active = getattr(connection, _ATTRIBUTE, None)

    if active is not None:
        if active != restaurant_id:
            raise TenantContextError("Already working for another restaurant.")
        with transaction.atomic():
            yield
        return

    inside_outer_transaction = connection.in_atomic_block
    with transaction.atomic():
        _set_database_setting(connection, str(restaurant_id))
        setattr(connection, _ATTRIBUTE, restaurant_id)
        try:
            yield
        finally:
            setattr(connection, _ATTRIBUTE, None)
        # A commit or rollback clears the setting. Releasing a savepoint does not, so
        # without this the rest of an outer transaction would keep access.
        if inside_outer_transaction and not connection.needs_rollback:
            _set_database_setting(connection, "")


def current_restaurant_id():
    restaurant_id = getattr(connections[DEFAULT_DB_ALIAS], _ATTRIBUTE, None)
    if restaurant_id is None:
        raise TenantContextError("Tenant data can only be used inside tenant_context().")
    return restaurant_id
