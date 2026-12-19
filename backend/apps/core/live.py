"""Telling open screens that something changed.

An event says what changed, never the content. The screen then loads the data through the
API, where permissions are checked. Nothing is sent before the transaction commits, so no
screen hears of something that was undone. See docs/ARCHITECTURE.md, section 4.
"""

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

logger = logging.getLogger(__name__)

ORDERS, KITCHEN, TABLES, CHAT = "orders", "kitchen", "tables", "chat"


def branch_group(branch_id, topic):
    return f"branch.{branch_id}.{topic}"


def session_group(session_id):
    return f"session.{session_id}"


def conversation_group(conversation_id):
    return f"conversation.{conversation_id}"


def restaurant_group(restaurant_id):
    return f"restaurant.{restaurant_id}"


def member_group(membership_id):
    return f"member.{membership_id}"


def _send(groups, message):
    layer = get_channel_layer()
    for group in groups:
        try:
            async_to_sync(layer.group_send)(group, message)
        except Exception:
            # The data is saved already. Screens also reload by themselves now and then, so a
            # broken connection to Redis must not turn a placed order into an error.
            logger.exception("Could not send a live event")


def tell(groups, event, **details):
    message = {"type": "live.event", "event": {"type": event, **details}}
    transaction.on_commit(lambda: _send(groups, message))


def order_changed(order, event="order.updated"):
    tell(
        [
            branch_group(order.branch_id, ORDERS),
            branch_group(order.branch_id, KITCHEN),
            session_group(order.session_id),
        ],
        event,
        id=str(order.id),
        version=order.version,
    )


def session_changed(session, event="session.updated"):
    tell(
        [
            branch_group(session.branch_id, ORDERS),
            branch_group(session.branch_id, TABLES),
            session_group(session.id),
        ],
        event,
        id=str(session.id),
    )


def table_changed(table):
    tell([branch_group(table.branch_id, TABLES)], "table.updated", id=str(table.id))


def access_changed(restaurant_id):
    """Every open socket of the restaurant checks again what its person may do."""
    transaction.on_commit(
        lambda: _send([restaurant_group(restaurant_id)], {"type": "access.changed"})
    )
