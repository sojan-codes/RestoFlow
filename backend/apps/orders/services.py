"""Everything that changes a visit, a cart or an order.

Called inside a tenant context. Each function locks the visit or the order first, so two
people at one table, or a guest and the kitchen, cannot work from different pictures.
"""

import hashlib
import secrets
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from statistics import median
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db import connection
from django.db.models import F, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from apps.core import live
from apps.core.errors import Conflict
from apps.menu.models import MenuItem
from apps.menu.services import choose_options, items_with_options, offers
from apps.tables.models import DiningTable

from .models import (
    CartItem,
    Customer,
    Order,
    OrderEvent,
    OrderItem,
    OrderItemOption,
    SessionParticipant,
    TableSession,
    WaiterCall,
)

Status = Order.Status
Item = OrderItem.Status

MAX_PEOPLE = 50
MAX_CART = 100


class SessionEnded(APIException):
    status_code = 410
    default_code = "session_ended"
    default_detail = "Your visit at this table has ended. Scan the code to start again."


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


# --- visits --------------------------------------------------------------------------------


def lock_session(session_id, branch=None):
    """The open visit, locked. Cart, orders and leaving all wait for each other here."""
    sessions = TableSession.objects.select_for_update(of=("self",)).filter(
        id=session_id, closed_at=None
    )
    if branch:
        sessions = sessions.filter(branch=branch)
    session = sessions.select_related("table", "branch").first()
    if session is None:
        raise NotFound() if branch else SessionEnded()
    return session


def open_session(table, *, waiter=None):
    """The table's open visit, starting one if there is none. The table must be locked."""
    session = TableSession.objects.filter(table=table, closed_at=None).first()
    if session is None:
        session = TableSession.objects.create(
            restaurant_id=table.restaurant_id,
            branch_id=table.branch_id,
            table=table,
            waiter=waiter,
        )
        live.session_changed(session, "session.opened")
    return session


def lock_table(table_id, branch):
    table = (
        DiningTable.objects.select_for_update()
        .filter(id=table_id, branch=branch, is_archived=False)
        .first()
    )
    if table is None:
        raise ValidationError({"table_id": ["This table does not exist."]})
    return table


def join(code, *, display_name, user=None):
    """Sit down at the table of a QR code. Returns the participant and their secret."""
    table = DiningTable.objects.select_for_update().get(id=code.table_id)
    session = open_session(table)
    if session.participants.count() >= MAX_PEOPLE:
        raise Conflict("Too many people have joined this table.", code="table_full")
    customer = None
    if user and user.is_authenticated:
        customer, _ = Customer.objects.get_or_create(restaurant_id=table.restaurant_id, user=user)
    token = secrets.token_urlsafe(32)
    participant = SessionParticipant.objects.create(
        restaurant_id=table.restaurant_id,
        branch_id=table.branch_id,
        session=session,
        customer=customer,
        display_name=display_name,
        token_hash=hash_token(token),
    )
    live.session_changed(session)
    return participant, token


def start_pickup(branch, *, user, name, phone):
    """Begin an order to pick up. Needs an account, so that there is someone to ask for."""
    if not branch.accepts_pickup:
        raise Conflict("This branch does not offer pickup.", code="no_pickup")
    require_open(branch)
    owner = {"restaurant_id": branch.restaurant_id, "branch_id": branch.id}
    customer, _ = Customer.objects.get_or_create(restaurant_id=branch.restaurant_id, user=user)
    session = TableSession.objects.create(
        **owner, kind=TableSession.Kind.PICKUP, contact_name=name, contact_phone=phone
    )
    token = secrets.token_urlsafe(32)
    participant = SessionParticipant.objects.create(
        **owner,
        session=session,
        customer=customer,
        display_name=name[:40],
        token_hash=hash_token(token),
    )
    return participant, token


def require_open(branch):
    if not branch.is_open():
        raise Conflict("The restaurant is closed at the moment.", code="closed")


def find_participant(token):
    """The person behind the secret in a browser, while their visit lasts, or None."""
    if not token:
        return None
    return (
        SessionParticipant.objects.select_related("session__table", "session__branch")
        .filter(token_hash=hash_token(token), session__closed_at=None)
        .first()
    )


def close_session(session):
    """The party has left. What was served is complete, and the table needs cleaning."""
    if session.orders.filter(status__in=Order.OPEN).exists():
        raise Conflict("Some orders have not been served yet.", code="orders_open")
    now = timezone.now()
    for order in session.orders.filter(status=Status.SERVED):
        order.status = Status.COMPLETED
        _save(order, "completed")
    session.cart.all().delete()
    session.calls.filter(handled_at=None).update(handled_at=now)
    session.closed_at = now
    session.save()
    # Nothing to clean after a pickup: no table has an empty ID.
    DiningTable.objects.filter(id=session.table_id).update(
        cleaning_status=DiningTable.Cleaning.NEEDED
    )
    live.session_changed(session, "session.closed")


def transfer(session, table_id):
    """Move the party, with its orders, to a free table of the same branch."""
    if session.kind == TableSession.Kind.PICKUP:
        raise Conflict("This is an order to pick up.", code="pickup")
    # Always in the same order, so two moves at once cannot wait for each other for ever.
    ids = sorted([session.table_id, table_id])
    list(DiningTable.objects.select_for_update().filter(id__in=ids).order_by("id"))
    table = lock_table(table_id, session.branch)
    if TableSession.objects.filter(table=table, closed_at=None).exists():
        raise Conflict("Someone is sitting at that table.", code="table_occupied")
    DiningTable.objects.filter(id=session.table_id).update(
        cleaning_status=DiningTable.Cleaning.NEEDED
    )
    session.table = table
    session.save()
    live.session_changed(session)


# --- lines ---------------------------------------------------------------------------------


@dataclass
class Line:
    """A dish with its choices, checked against the menu, with the price of this moment."""

    item: MenuItem
    unit_price: Decimal
    quantity: int
    note: str = ""
    options: list = field(default_factory=list)
    participant: SessionParticipant | None = None


def price_lines(branch, entries):
    """Turn what someone asked for into lines. Only the server ever decides a price."""
    ids = {entry["item_id"] for entry in entries}
    found = {
        offer.item.id: offer for offer in offers(branch, items_with_options().filter(id__in=ids))
    }
    lines = []
    for entry in entries:
        offer = found.get(entry["item_id"])
        if offer is None:
            raise Conflict("A dish is no longer on the menu.", code="item_unavailable")
        if not offer.is_available:
            raise Conflict(f"{offer.item.name} is sold out.", code="item_unavailable")
        options = choose_options(offer.item, entry.get("options", []))
        price = offer.price + sum(option.price_change for option in options)
        lines.append(
            Line(
                item=offer.item,
                unit_price=max(price, Decimal(0)),
                quantity=entry["quantity"],
                note=entry.get("note", ""),
                options=options,
                participant=entry.get("participant"),
            )
        )
    return lines


# --- cart ----------------------------------------------------------------------------------


def add_to_cart(participant, data):
    session = lock_session(participant.session_id)
    if session.cart.count() >= MAX_CART:
        raise Conflict("The cart is full. Send the order first.", code="cart_full")
    price_lines(session.branch, [data])  # Only to check it now instead of at the end.
    CartItem.objects.create(
        restaurant_id=session.restaurant_id,
        branch_id=session.branch_id,
        session=session,
        participant=participant,
        item_id=data["item_id"],
        options=[str(option) for option in data["options"]],
        quantity=data["quantity"],
        note=data["note"],
    )
    live.tell([live.session_group(session.id)], "cart.updated")


def own_cart_item(participant, cart_item_id):
    lock_session(participant.session_id)
    row = participant.cart.filter(id=cart_item_id).first()
    if row is None:
        raise NotFound()
    return row


def change_cart_item(participant, cart_item_id, *, quantity, note):
    row = own_cart_item(participant, cart_item_id)
    row.quantity, row.note = quantity, note
    row.save()
    live.tell([live.session_group(participant.session_id)], "cart.updated")


def remove_cart_item(participant, cart_item_id):
    own_cart_item(participant, cart_item_id).delete()
    live.tell([live.session_group(participant.session_id)], "cart.updated")


def place_cart(participant, *, note):
    """Send everything in the table's cart to the kitchen, as one order."""
    session = lock_session(participant.session_id)
    rows = list(session.cart.select_related("participant").order_by("id"))
    if not rows:
        raise Conflict("The cart is empty.", code="cart_empty")
    if session.kind == TableSession.Kind.PICKUP:
        require_open(session.branch)
    entries = [
        {
            "item_id": row.item_id,
            "options": [UUID(option) for option in row.options],
            "quantity": row.quantity,
            "note": row.note,
            "participant": row.participant,
        }
        for row in rows
    ]
    order = _create_order(
        session, price_lines(session.branch, entries), note, participant=participant
    )
    session.cart.all().delete()
    live.tell([live.session_group(session.id)], "cart.updated")
    return order


# --- orders --------------------------------------------------------------------------------


def _next_number(branch, day):
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO orders_ordercounter (id, restaurant_id, branch_id, business_day,"
            " last_number) VALUES (gen_random_uuid(), %s, %s, %s, 1)"
            " ON CONFLICT (branch_id, business_day)"
            " DO UPDATE SET last_number = orders_ordercounter.last_number + 1"
            " RETURNING last_number",
            [branch.restaurant_id, branch.id, day],
        )
        return cursor.fetchone()[0]


def _create_order(session, lines, note, *, participant=None, member=None, actor=None):
    branch = session.branch
    owner = {"restaurant_id": session.restaurant_id, "branch_id": session.branch_id}
    day = branch.business_day()
    order = Order.objects.create(
        **owner,
        session=session,
        business_day=day,
        number=_next_number(branch, day),
        note=note,
        participant=participant,
        member=member,
    )
    for line in lines:
        row = OrderItem.objects.create(
            **owner,
            order=order,
            item=line.item,
            participant=line.participant,
            name=line.item.name,
            unit_price=line.unit_price,
            quantity=line.quantity,
            note=line.note,
        )
        OrderItemOption.objects.bulk_create(
            OrderItemOption(
                **owner,
                order_item=row,
                option_id=option.id,
                name=option.name,
                price_change=option.price_change,
            )
            for option in line.options
        )
    _record(order, "placed", actor)
    live.order_changed(order, "order.placed")
    return order


def place_for_table(session, entries, *, note, member, actor):
    """An order taken by a waiter."""
    return _create_order(
        session, price_lines(session.branch, entries), note, member=member, actor=actor
    )


def lock_order(order_id, branch=None, session_id=None):
    orders = Order.objects.select_for_update(of=("self",)).filter(id=order_id)
    if branch:
        orders = orders.filter(branch=branch)
    if session_id:
        orders = orders.filter(session_id=session_id)
    order = orders.select_related("branch", "session").first()
    if order is None:
        raise NotFound()
    return order


def lock_item(item_id, **scope):
    """The line and its order. The order is what gets locked."""
    order_id = OrderItem.objects.filter(id=item_id).values_list("order_id", flat=True).first()
    order = lock_order(order_id, **scope)
    return order, order.items.get(id=item_id)


def _record(order, event, actor=None, **data):
    OrderEvent.objects.create(
        restaurant_id=order.restaurant_id,
        branch_id=order.branch_id,
        order=order,
        type=event,
        actor=actor,
        data=data,
    )


def _save(order, event, actor=None, **data):
    order.version += 1
    order.save()
    _record(order, event, actor, **data)
    live.order_changed(order)


def update_status(order):
    """Work out the order's status from its items."""
    statuses = {item.status for item in order.items.all()} - {Item.CANCELLED}
    now = timezone.now()
    if not statuses:
        order.status = Status.CANCELLED
    elif statuses == {Item.SERVED}:
        order.status, order.served_at = Status.SERVED, order.served_at or now
    elif statuses <= {Item.READY, Item.SERVED}:
        order.status, order.ready_at = Status.READY, order.ready_at or now
    elif statuses != {Item.WAITING}:
        order.status, order.started_at = Status.PREPARING, order.started_at or now
        order.ready_at = None


def _refuse_unless(order, *allowed):
    if order.status not in allowed:
        raise Conflict(f"This order is already {order.status}.", code="wrong_status")


def accept(order, actor):
    _refuse_unless(order, Status.PLACED)
    order.status = Status.ACCEPTED
    _save(order, "accepted", actor)


def _move_items(order, before, after, event, actor, item=None):
    rows = order.items.filter(status__in=before)
    if item:
        rows = rows.filter(id=item.id)
    _use_stock(order, rows, actor)
    if not rows.update(status=after):
        raise Conflict("This is not possible any more.", code="wrong_status")
    update_status(order)
    _save(order, event, actor, **({"item": str(item.id)} if item else {}))


def _use_stock(order, rows, actor):
    """From the moment the kitchen starts on a dish, its ingredients are gone."""
    # Stock builds on orders, so this one step back is looked up only when needed.
    from apps.inventory.services import use_for

    begun = list(rows.filter(status=Item.WAITING).prefetch_related("options"))
    if begun:
        use_for(order.branch, begun, actor)


def start(order, actor):
    """From here on, guests cannot change it."""
    _refuse_unless(order, Status.PLACED, Status.ACCEPTED, Status.PREPARING)
    _move_items(order, [Item.WAITING], Item.PREPARING, "started", actor)


def mark_ready(order, actor, item=None):
    _refuse_unless(order, Status.PLACED, Status.ACCEPTED, Status.PREPARING)
    _move_items(order, [Item.WAITING, Item.PREPARING], Item.READY, "ready", actor, item)


def undo_ready(order, actor, item):
    """For a wrong tap in the kitchen."""
    _refuse_unless(order, Status.PREPARING, Status.READY)
    _move_items(order, [Item.READY], Item.PREPARING, "not_ready", actor, item)


def serve(order, actor, item=None):
    _refuse_unless(order, Status.PREPARING, Status.READY)
    _move_items(order, [Item.READY], Item.SERVED, "served", actor, item)


def set_priority(order, priority, actor):
    _refuse_unless(order, *Order.OPEN)
    order.priority = priority
    _save(order, "priority", actor, priority=priority)


def _check_version(order, version):
    if order.version != version:
        raise Conflict("Someone changed this order. Look at it again.", code="version_conflict")


def change_item(order, item, *, quantity, note, version, actor=None):
    """Possible only until the kitchen starts."""
    _check_version(order, version)
    if item.status != Item.WAITING:
        raise Conflict("The kitchen has already started on this.", code="already_started")
    refuse_billed([item])
    before = item.quantity
    item.quantity, item.note = quantity, note
    item.save()
    _save(order, "item_changed", actor, item=str(item.id), before=before, after=quantity)


def cancel_item(order, item, *, reason="", actor=None, may_stop_kitchen=False):
    if item.status in (Item.SERVED, Item.CANCELLED) or order.status == Status.COMPLETED:
        raise Conflict("This cannot be cancelled any more.", code="wrong_status")
    refuse_billed([item])
    if item.status != Item.WAITING:
        _require_stop(may_stop_kitchen, reason)
    item.status, item.cancel_reason = Item.CANCELLED, reason
    item.save()
    update_status(order)
    _save(order, "item_cancelled", actor, item=str(item.id), reason=reason)


def cancel_order(order, *, reason="", actor=None, may_stop_kitchen=False):
    _refuse_unless(order, *Order.OPEN)
    rows = order.items.exclude(status=Item.CANCELLED)
    if rows.filter(status=Item.SERVED).exists():
        raise Conflict("Part of it was served already.", code="wrong_status")
    refuse_billed(rows)
    if rows.exclude(status=Item.WAITING).exists():
        _require_stop(may_stop_kitchen, reason)
    rows.update(status=Item.CANCELLED, cancel_reason=reason)
    update_status(order)
    _save(order, "cancelled", actor, reason=reason)


def refuse_billed(items):
    # Billing builds on orders, so this one step back is looked up only when needed.
    from apps.billing.services import refuse_billed as check

    check(items)


def _require_stop(may_stop_kitchen, reason):
    """Food that is being made costs money, so this takes a permission and a reason."""
    if not may_stop_kitchen:
        raise PermissionDenied(
            "The kitchen has already started. Ask someone who may cancel it.",
            code="already_started",
        )
    if not reason:
        raise ValidationError({"reason": ["Say why, because the kitchen has already started."]})


# --- waiter calls --------------------------------------------------------------------------


def call_waiter(participant, reason):
    session = lock_session(participant.session_id)
    _, created = WaiterCall.objects.get_or_create(
        restaurant_id=session.restaurant_id,
        branch_id=session.branch_id,
        session=session,
        reason=reason,
        handled_at=None,
    )
    if created:
        live.session_changed(session, "waiter.called")


def answer_call(call, member):
    call.handled_at, call.handled_by = timezone.now(), member
    call.save()
    live.session_changed(call.session, "waiter.answered")


# --- how the day is going ------------------------------------------------------------------


def today(branch):
    now = timezone.now()
    day = branch.business_day(now)
    orders = Order.objects.filter(branch=branch).exclude(status=Status.CANCELLED)
    here = list(orders.filter(business_day=day).values("placed_at", "ready_at", "status"))
    items = OrderItem.objects.filter(
        order__in=orders.filter(business_day=day), branch=branch
    ).exclude(status=Item.CANCELLED)
    zone = ZoneInfo(branch.timezone)
    hours = Counter(row["placed_at"].astimezone(zone).hour for row in here)
    first = branch.day_starts_at.hour
    waits = [
        (row["ready_at"] - row["placed_at"]).total_seconds() / 60 for row in here if row["ready_at"]
    ]
    tables = DiningTable.objects.filter(branch=branch, is_archived=False)
    visits = TableSession.objects.filter(branch=branch)
    return {
        "business_day": day,
        "orders": len(here),
        "orders_last_week": orders.filter(
            business_day=day - timedelta(days=7), placed_at__lte=now - timedelta(days=7)
        ).count(),
        "ordered_value": items.aggregate(
            total=Coalesce(Sum(F("unit_price") * F("quantity")), Decimal("0.00"))
        )["total"],
        "open_orders": sum(row["status"] in Order.OPEN for row in here),
        "visits": visits.filter(orders__business_day=day).distinct().count(),
        "minutes_to_ready": round(median(waits)) if waits else None,
        "tables": tables.count(),
        "tables_taken": visits.filter(closed_at=None, table__isnull=False).count(),
        # A business day starts in the morning, so the hours after midnight come last.
        "hours": [{"hour": (first + n) % 24, "orders": hours[(first + n) % 24]} for n in range(24)],
        "dishes": list(
            items.values("name")
            .annotate(quantity=Sum("quantity"))
            .order_by("-quantity", "name")[:5]
        ),
    }
