"""From scanning a code to an empty table, and every way to get it wrong."""

import threading
import uuid

import pytest
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.core.management import call_command
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.access.models import Membership
from apps.audit.models import AuditLog
from apps.menu.models import BranchMenuItem, MenuCategory, MenuItem, Option, OptionGroup
from apps.orders.consumers import ENDED, NOT_ALLOWED, LiveConsumer
from apps.orders.models import (
    Customer,
    IdempotencyKey,
    Order,
    OrderEvent,
    SessionParticipant,
    TableSession,
)
from apps.orders.services import hash_token
from apps.tables.models import DiningTable, Floor, TableQr
from apps.tenancy.context import tenant_context, user_context
from apps.tenancy.models import DAYS, Branch, Restaurant
from config.asgi import application

from .conftest import Browser, make_user, sign_in
from .test_restaurant_access import Actor, P, code, make_member, make_role


def set_up(tenant):
    """Two tables at the main branch, one at the second, and three dishes."""
    owner = {"restaurant": tenant.restaurant}
    with tenant_context(tenant.id):
        tenant.tables = []
        for branch, labels in ((tenant.main, ("1", "2")), (tenant.second, ("S1",))):
            floor = Floor.objects.create(**owner, branch=branch, name="Ground")
            for label in labels:
                table = DiningTable.objects.create(**owner, branch=branch, floor=floor, label=label)
                tenant.tables.append(table)
        tenant.codes = [TableQr.for_table(table).token for table in tenant.tables]
        food = MenuCategory.objects.create(**owner, name="Food")
        tenant.momo = MenuItem.objects.create(**owner, category=food, name="Momo", price=200)
        tenant.tea = MenuItem.objects.create(**owner, category=food, name="Tea", price="60.50")
        group = OptionGroup.objects.create(
            **owner, item=tenant.momo, name="Style", min_choices=1, max_choices=1
        )
        tenant.steamed = Option.objects.create(**owner, group=group, name="Steamed")
        tenant.fried = Option.objects.create(**owner, group=group, name="Fried", price_change=30)
    return tenant


@pytest.fixture
def shop(a):
    return set_up(a)


class Guest:
    def __init__(self, tenant, name="Asha", table=0, browser=None):
        self.tenant, self.browser = tenant, browser or Browser()
        self.base = f"/public/{tenant.restaurant.slug}"
        self.joined = self.post("sessions/", {"token": tenant.codes[table], "display_name": name})

    def post(self, path, data=None, **headers):
        return self.browser.post(f"{self.base}/{path}", data, headers=headers)

    def put(self, path, data):
        return self.browser.put(f"{self.base}/{path}", data)

    def see(self):
        return self.browser.get(f"{self.base}/session/")

    def add(self, item, *options, **more):
        data = {"item_id": str(item.id), "options": [str(o.id) for o in options]} | more
        return self.post("cart/", data)

    def order(self, key=None, **data):
        return self.post("orders/", data, **{"Idempotency-Key": key or uuid.uuid4().hex})


class Staff(Actor):
    def __init__(self, user, tenant, branch=None):
        super().__init__(user, tenant)
        self.here = f"branches/{(branch or tenant.main).id}"

    def do(self, path, data=None, **headers):
        return self.browser.post(f"{self.base}/{self.here}/{path}", data, headers=headers)

    def see(self, path):
        response = self.get(f"{self.here}/{path}")
        return response.json()["results"] if response.status_code == 200 else response

    def change(self, path, data):
        return self.put(f"{self.here}/{path}", data)


def person(tenant, name, *permissions, tier="employee"):
    role = make_role(tenant, f"Role of {name}", permissions, tier=tier)
    return Staff(make_member(tenant, name, (role, tenant.main)).user, tenant)


def settle(tenant, session_id):
    """Pay everything a party owes, in cash."""
    owner = Staff(tenant.owner, tenant)
    bill = owner.do(f"sessions/{session_id}/bills/").json()
    data = {"method": "cash", "amount": bill["total"]}
    paid = owner.do(f"bills/{bill['id']}/payments/", data, **{"Idempotency-Key": uuid.uuid4().hex})
    assert paid.json()["status"] == "paid"


@pytest.fixture
def cook(shop):
    return person(shop, "cook", P.KITCHEN_VIEW, P.KITCHEN_UPDATE)


@pytest.fixture
def waiter(shop):
    return Staff(shop.waiter, shop)


@pytest.fixture
def ordered(shop):
    """A guest whose two momo are in the kitchen's list."""
    guest = Guest(shop)
    guest.add(shop.momo, shop.fried, quantity=2, note="No onions")
    assert guest.order().status_code == 201
    return guest


def first(guest):
    return guest.see().json()["orders"][0]


class TestFromCodeToTable:
    def test_full_path(self, shop, cook, waiter):
        guest = Guest(shop)
        assert guest.joined.status_code == 201
        assert guest.joined.json()["table"] == "1"
        cart = guest.add(shop.momo, shop.fried, quantity=2).json()["cart"]
        assert (cart[0]["unit_price"], cart[0]["options"]) == ("230.00", ["Fried"])
        guest.add(shop.tea)
        placed = guest.order(note="Birthday").json()
        assert placed["cart"] == []
        assert placed["total"] == "520.50"
        order = placed["orders"][0]
        assert (order["number"], order["status"], order["note"]) == (1, "placed", "Birthday")

        [ticket] = cook.see("kitchen/")
        assert (ticket["table"], len(ticket["items"])) == ("1", 2)
        path = f"kitchen/orders/{ticket['id']}"
        assert cook.do(f"{path}/accept/").json()["status"] == "accepted"
        assert cook.do(f"{path}/start/").json()["status"] == "preparing"
        tea = next(i for i in ticket["items"] if i["name"] == "Tea")
        partly = cook.do(f"kitchen/items/{tea['id']}/ready/").json()
        assert partly["status"] == "preparing"
        assert waiter.do(f"order-items/{tea['id']}/serve/").json()["status"] == "preparing"
        assert cook.do(f"{path}/ready/").json()["status"] == "ready"
        assert waiter.do(f"orders/{ticket['id']}/serve/").json()["status"] == "served"
        assert cook.see("kitchen/") == []
        assert first(guest)["status"] == "served"

        [visit] = waiter.see("sessions/")
        assert visit["total"] == "520.50" and visit["guests"] == ["Asha"]
        settle(shop, visit["id"])
        assert waiter.do(f"sessions/{visit['id']}/close/").status_code == 204
        assert guest.see().status_code == 410
        tables = {t["label"]: t for t in waiter.see("tables/")}
        assert (tables["1"]["cleaning_status"], tables["1"]["is_occupied"]) == ("needed", False)
        with tenant_context(shop.id):
            assert Order.objects.get().status == "completed"
            assert list(OrderEvent.objects.order_by("id").values_list("type", flat=True)) == [
                "placed",
                "accepted",
                "started",
                "ready",
                "served",
                "ready",
                "served",
                "completed",
            ]

    def test_a_table_orders_together(self, shop):
        asha, bina = Guest(shop, "Asha"), Guest(shop, "Bina")
        asha.add(shop.tea)
        seen = bina.add(shop.momo, shop.steamed).json()
        assert seen["people"] == ["Asha", "Bina"]
        assert [(c["added_by"], c["is_mine"]) for c in seen["cart"]] == [
            ("Asha", False),
            ("Bina", True),
        ]
        [order] = bina.order().json()["orders"]
        assert [i["ordered_by"] for i in order["items"]] == ["Asha", "Bina"]
        assert len(asha.see().json()["orders"]) == 1

    def test_numbers_count_up_per_branch(self, shop, ordered):
        again, elsewhere = Guest(shop, table=1), Guest(shop, table=2)
        for guest in (again, elsewhere):
            guest.add(shop.tea)
            guest.order()
        assert (first(again)["number"], first(elsewhere)["number"]) == (2, 1)

    def test_a_waiter_takes_an_order(self, shop, waiter):
        opened = waiter.do("sessions/", {"table_id": str(shop.tables[1].id)})
        assert opened.status_code == 201
        visit = opened.json()
        assert visit["waiter"]["full_name"] == "waiter-a"
        data = {"items": [{"item_id": str(shop.tea.id), "quantity": 3}]}
        key = {"Idempotency-Key": "a-random-key"}
        placed = waiter.do(f"sessions/{visit['id']}/orders/", data, **key)
        assert (placed.status_code, placed.json()["total"]) == (201, "181.50")
        # The guests can still join the same visit with their phones.
        assert len(Guest(shop, table=1).see().json()["orders"]) == 1


class TestPrices:
    def test_the_server_decides(self, shop):
        guest = Guest(shop)
        guest.add(shop.tea, unit_price="0.01", price="0.01")
        assert guest.order(total="0.01").json()["total"] == "60.50"

    def test_old_orders_keep_their_price(self, shop, ordered):
        with tenant_context(shop.id):
            MenuItem.objects.filter(id=shop.momo.id).update(price=999, name="Changed")
            OptionGroup.objects.all().delete()
        order = first(ordered)
        assert (order["total"], order["items"][0]["name"]) == ("460.00", "Momo")
        assert order["items"][0]["options"] == [{"name": "Fried", "price_change": "30.00"}]

    def test_the_branch_price_counts(self, shop):
        with tenant_context(shop.id):
            BranchMenuItem.objects.create(
                restaurant=shop.restaurant, branch=shop.main, item=shop.tea, price_override=75
            )
        guest = Guest(shop)
        guest.add(shop.tea)
        assert guest.order().json()["total"] == "75.00"

    def test_sold_out_between_choosing_and_ordering(self, shop):
        guest = Guest(shop)
        guest.add(shop.tea)
        with tenant_context(shop.id):
            BranchMenuItem.objects.create(
                restaurant=shop.restaurant, branch=shop.main, item=shop.tea, is_available=False
            )
        assert guest.see().json()["cart"][0]["is_available"] is False
        refused = guest.order()
        assert (refused.status_code, code(refused)) == (409, "item_unavailable")
        assert code(guest.add(shop.tea)) == "item_unavailable"
        assert len(guest.see().json()["cart"]) == 1

    def test_choices_must_fit_the_dish(self, shop):
        guest = Guest(shop)
        for options in ([], [shop.fried, shop.steamed], [shop.fried, shop.fried]):
            assert guest.add(shop.momo, *options).status_code == 400
        assert guest.add(shop.tea, shop.fried).status_code == 400

    @pytest.mark.parametrize("quantity", [0, -1, 51, "many"])
    def test_quantity(self, shop, quantity):
        assert Guest(shop).add(shop.tea, quantity=quantity).status_code == 400


class TestOrderingOnce:
    def test_a_repeated_request_orders_nothing_more(self, shop):
        guest = Guest(shop)
        guest.add(shop.tea)
        one = guest.order("the-same-key")
        again = guest.order("the-same-key")
        assert (one.status_code, again.status_code) == (201, 201)
        assert one.json() == again.json()
        assert len(guest.see().json()["orders"]) == 1

    def test_the_key_belongs_to_one_request(self, shop):
        guest = Guest(shop)
        guest.add(shop.tea)
        guest.order("the-same-key")
        assert code(guest.order("the-same-key", note="other")) == "key_reused"
        assert guest.post("orders/", {}).status_code == 400

    def test_a_failure_is_not_remembered(self, shop):
        guest = Guest(shop)
        assert code(guest.order("the-same-key")) == "cart_empty"
        guest.add(shop.tea)
        assert guest.order("the-same-key").status_code == 201

    def test_keys_are_deleted_after_a_day(self, shop, ordered):
        with tenant_context(shop.id):
            IdempotencyKey.objects.update(created_at=timezone.now() - timezone.timedelta(days=2))
        call_command("housekeeping")
        with tenant_context(shop.id):
            assert not IdempotencyKey.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_the_whole_table_presses_order_at_once(a):
    shop = set_up(a)
    guests = [Guest(shop, f"Guest {n}") for n in range(5)]
    guests[0].add(shop.tea)
    codes = []

    def press(guest):
        try:
            codes.append(guest.order().status_code)
        finally:
            connection.close()

    threads = [threading.Thread(target=press, args=(guest,)) for guest in guests]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(codes) == [201, 409, 409, 409, 409]
    assert len(guests[0].see().json()["orders"]) == 1


class TestChangingAnOrder:
    def item(self, guest):
        order = first(guest)
        return order, order["items"][0]

    def test_until_the_kitchen_starts(self, shop, ordered, cook):
        order, item = self.item(ordered)
        change = {"quantity": 3, "note": "", "version": order["version"]}
        assert ordered.put(f"order-items/{item['id']}/", change).json()["total"] == "690.00"
        stale = ordered.put(f"order-items/{item['id']}/", change)
        assert code(stale) == "version_conflict"
        cook.do(f"kitchen/orders/{order['id']}/start/")
        order, item = self.item(ordered)
        change["version"] = order["version"]
        assert code(ordered.put(f"order-items/{item['id']}/", change)) == "already_started"
        assert code(ordered.post(f"order-items/{item['id']}/cancel/")) == "already_started"
        assert first(ordered)["status"] == "preparing"

    def test_cancelling_the_last_item_cancels_the_order(self, ordered, cook):
        _, item = self.item(ordered)
        after = ordered.post(f"order-items/{item['id']}/cancel/").json()
        assert (after["orders"][0]["status"], after["total"]) == ("cancelled", "0.00")
        assert cook.see("kitchen/") == []

    def test_only_ones_own(self, shop, ordered):
        _, item = self.item(ordered)
        for other in (Guest(shop, "Bina"), Guest(shop, "Chiring", table=1)):
            assert other.post(f"order-items/{item['id']}/cancel/").status_code == 404

    def test_stopping_the_kitchen_takes_permission_and_a_reason(self, shop, ordered, cook, waiter):
        order, item = self.item(ordered)
        cook.do(f"kitchen/orders/{order['id']}/start/")
        for path in (f"orders/{order['id']}/cancel/", f"order-items/{item['id']}/cancel/"):
            assert code(waiter.do(path, {"reason": "x"})) == "already_started"
        boss = Staff(shop.manager, shop)
        path = f"orders/{order['id']}/cancel/"
        assert boss.do(path).status_code == 400
        assert boss.do(path, {"reason": "Guest left"}).json()["status"] == "cancelled"
        with tenant_context(shop.id):
            event = OrderEvent.objects.latest("id")
        assert (event.type, event.data, event.actor_id) == (
            "cancelled",
            {"reason": "Guest left"},
            shop.manager.id,
        )

    def test_a_waiter_can_cancel_before_it_starts(self, ordered, waiter):
        order, _ = self.item(ordered)
        assert waiter.do(f"orders/{order['id']}/cancel/").json()["status"] == "cancelled"
        assert code(waiter.do(f"orders/{order['id']}/cancel/")) == "wrong_status"

    def test_steps_cannot_be_skipped_backwards(self, ordered, cook, waiter):
        order, item = self.item(ordered)
        assert code(waiter.do(f"orders/{order['id']}/serve/")) == "wrong_status"
        cook.do(f"kitchen/orders/{order['id']}/ready/")
        undone = cook.do(f"kitchen/items/{item['id']}/undo/").json()
        assert (undone["status"], undone["ready_at"]) == ("preparing", None)
        cook.do(f"kitchen/orders/{order['id']}/ready/")
        waiter.do(f"orders/{order['id']}/serve/")
        for path in ("start", "ready", "accept"):
            assert code(cook.do(f"kitchen/orders/{order['id']}/{path}/")) == "wrong_status"
        assert code(waiter.do(f"order-items/{item['id']}/cancel/")) == "wrong_status"

    def test_history_cannot_be_rewritten(self, shop, ordered):
        with tenant_context(shop.id):
            for change in (
                lambda: OrderEvent.objects.update(type="x"),
                lambda: OrderEvent.objects.all().delete(),
            ):
                with pytest.raises(DatabaseError), transaction.atomic():
                    change()


class TestManaging:
    def test_urgent_orders_come_first(self, shop, ordered, cook, waiter):
        late = Guest(shop, table=1)
        late.add(shop.tea)
        late.order()
        boss = Staff(shop.manager, shop)
        path = f"orders/{first(late)['id']}/priority/"
        assert waiter.do(path, {"priority": 1}).status_code == 403
        assert boss.do(path, {"priority": 1}).json()["priority"] == 1
        assert [t["table"] for t in cook.see("kitchen/")] == ["2", "1"]

    def test_moving_to_another_table(self, shop, ordered, cook):
        boss = Staff(shop.manager, shop)
        [visit] = boss.see("sessions/")
        move = f"sessions/{visit['id']}/transfer/"
        # Another branch's table, then a taken one, then a free one.
        assert boss.do(move, {"table_id": str(shop.tables[2].id)}).status_code == 400
        other = Guest(shop, "Bina", table=1)
        assert code(boss.do(move, {"table_id": str(shop.tables[1].id)})) == "table_occupied"
        [second] = [s for s in boss.see("sessions/") if s["table"] == "2"]
        boss.do(f"sessions/{second['id']}/close/")
        assert other.see().status_code == 410
        assert boss.do(move, {"table_id": str(shop.tables[1].id)}).json()["table"] == "2"
        assert cook.see("kitchen/")[0]["table"] == "2"
        assert ordered.see().json()["table"] == "2"

    def test_assigning_a_waiter(self, shop, ordered, cook):
        boss = Staff(shop.manager, shop)
        [visit] = boss.see("sessions/")
        names = {w["full_name"]: w["id"] for w in boss.see("waiters/")}
        assert "waiter-a" in names and "cook" not in names
        path = f"sessions/{visit['id']}/waiter/"
        assert boss.do(path, {"member_id": names["waiter-a"]}).json()["waiter"] == {
            "id": names["waiter-a"],
            "full_name": "waiter-a",
        }
        with tenant_context(shop.id):
            unfit = Membership.objects.get(user__full_name="cook").id
        assert boss.do(path, {"member_id": str(unfit)}).status_code == 400
        assert boss.do(path, {"member_id": None}).json()["waiter"] is None

    def test_a_table_with_open_orders_cannot_be_closed(self, ordered, waiter):
        [visit] = waiter.see("sessions/")
        assert code(waiter.do(f"sessions/{visit['id']}/close/")) == "orders_open"

    def test_a_table_with_guests_cannot_be_removed(self, shop, ordered):
        boss = Staff(shop.manager, shop)
        assert code(boss.do(f"tables/{shop.tables[0].id}/remove/")) == "table_occupied"

    def test_calling_the_waiter(self, shop, ordered, waiter):
        assert ordered.post("waiter-calls/", {"reason": "bill"}).json()["open_calls"] == ["bill"]
        ordered.post("waiter-calls/", {"reason": "bill"})  # Impatience changes nothing.
        [call] = waiter.see("waiter-calls/")
        assert (call["table"], call["reason"]) == ("1", "bill")
        assert waiter.do(f"waiter-calls/{call['id']}/done/").status_code == 204
        assert ordered.see().json()["open_calls"] == []
        assert waiter.do(f"waiter-calls/{call['id']}/done/").status_code == 404


class TestBranchesAndRestaurantsStayApart:
    def test_staff_of_another_branch(self, shop, ordered):
        order = first(ordered)
        item = order["items"][0]["id"]
        role = make_role(shop, "All", [P.ORDER_VIEW, P.ORDER_UPDATE, P.KITCHEN_UPDATE])
        user = make_member(shop, "there", (role, shop.second)).user
        there = Staff(user, shop, shop.second)
        assert there.see("sessions/") == []
        for path in (
            f"orders/{order['id']}/cancel/",
            f"order-items/{item}/cancel/",
            f"kitchen/orders/{order['id']}/start/",
            f"kitchen/items/{item}/ready/",
            f"sessions/{order['session_id']}/close/",
        ):
            assert there.do(path).status_code == 404, path
        assert first(ordered)["status"] == "placed"

    def test_a_guest_of_one_restaurant_is_nobody_at_another(self, shop, b, ordered):
        set_up(b)
        name = f"guest-{shop.id.hex}"
        secret = ordered.browser.client.cookies[name].value
        ordered.browser.client.cookies[f"guest-{b.id.hex}"] = secret
        assert ordered.browser.get(f"/public/{b.restaurant.slug}/session/").status_code == 410
        assert Guest(shop, browser=Browser()).joined.status_code == 201
        token = {"token": shop.codes[0], "display_name": "x"}
        assert Browser().post(f"/public/{b.restaurant.slug}/sessions/", token).status_code == 404


class TestTheGuestsSecret:
    def test_is_hidden_from_scripts_and_not_stored(self, shop):
        guest = Guest(shop)
        cookie = guest.browser.client.cookies[f"guest-{shop.id.hex}"]
        assert cookie["httponly"] and cookie["samesite"] == "Lax"
        assert cookie.value not in guest.joined.content.decode()
        with tenant_context(shop.id):
            stored = SessionParticipant.objects.get().token_hash
        assert stored == hash_token(cookie.value) != cookie.value

    def test_without_it_there_is_nothing(self, shop, ordered):
        stranger = Browser()
        base = f"/public/{shop.restaurant.slug}"
        assert stranger.get(f"{base}/session/").status_code == 410
        assert stranger.post(f"{base}/orders/", {}).status_code == 410

    def test_changes_need_a_csrf_token(self, shop, ordered):
        path = f"/public/{shop.restaurant.slug}/waiter-calls/"
        assert ordered.browser.post(path, {}, token="wrong").status_code == 403

    def test_a_suspended_restaurant_takes_no_orders(self, shop, ordered):
        with tenant_context(shop.id):
            Restaurant.objects.filter(id=shop.id).update(status="suspended")
        assert ordered.see().status_code == 404

    def test_joining_is_limited(self, shop):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr("apps.orders.guest_views.JOINS_PER_ADDRESS", 1)
            assert Guest(shop).joined.status_code == 201
            assert Guest(shop).joined.status_code == 429


def test_an_account_finds_its_own_visits_only(shop, b):
    set_up(b)
    asha, other = make_user("asha"), make_user("other")
    for tenant in (shop, b):
        Guest(tenant, browser=sign_in(asha))
    Guest(shop, browser=sign_in(other))
    with user_context(asha.pk):
        assert {c.restaurant_id for c in Customer._base_manager.all()} == {shop.id, b.id}
        assert not TableSession._base_manager.exists()
    with tenant_context(shop.id):
        assert Customer._base_manager.count() == 2


def test_orders_are_not_in_the_audit_log(shop, ordered):
    """They have their own history. The audit log is about power, not about soup."""
    with tenant_context(shop.id):
        assert not AuditLog.objects.filter(target_type="order").exists()


# --- live events ---------------------------------------------------------------------------


def socket(path, cookies):
    cookie = "; ".join(f"{name}={morsel.value}" for name, morsel in cookies.items())
    headers = [
        (b"origin", b"http://localhost"),
        (b"host", b"localhost"),
        (b"cookie", cookie.encode()),
    ]
    return WebsocketCommunicator(application, path, headers=headers)


def staff_socket(actor, branch):
    path = f"/ws/restaurants/{actor.tenant.id}/branches/{branch.id}/"
    return socket(path, actor.browser.client.cookies)


async def closed_with(ws):
    assert (await ws.connect())[0]
    message = await ws.receive_output()
    assert message["type"] == "websocket.close"
    return message["code"]


@pytest.mark.django_db(transaction=True)
class TestLiveEvents:
    async def test_the_kitchen_and_the_guest_hear_of_changes(self, a):
        shop = await database_sync_to_async(set_up)(a)
        do = database_sync_to_async
        cook = await do(person)(shop, "cook", P.KITCHEN_VIEW, P.KITCHEN_UPDATE)
        guest = await do(Guest)(shop)
        kitchen = staff_socket(cook, shop.main)
        table = socket(f"/ws/public/{shop.restaurant.slug}/session/", guest.browser.client.cookies)
        assert (await kitchen.connect())[0] and (await table.connect())[0]

        await do(guest.add)(shop.tea)
        assert (await table.receive_json_from())["type"] == "cart.updated"
        assert await kitchen.receive_nothing()  # The kitchen does not care about carts.
        placed = (await do(guest.order)()).json()["orders"][0]
        event = await kitchen.receive_json_from()
        assert event == {"type": "order.placed", "id": placed["id"], "version": 1}
        assert (await table.receive_json_from())["type"] == "order.placed"
        assert (await table.receive_json_from())["type"] == "cart.updated"
        await do(cook.do)(f"kitchen/orders/{placed['id']}/start/")
        assert (await table.receive_json_from())["version"] == 2
        for ws in (kitchen, table):
            await ws.disconnect()

    async def test_who_may_not_listen(self, a, b):
        do = database_sync_to_async
        waiter = await do(Staff)(a.waiter, a)
        assert await closed_with(staff_socket(waiter, a.second)) == NOT_ALLOWED
        stranger = await do(Staff)(b.owner, a)
        assert await closed_with(staff_socket(stranger, a.main)) == NOT_ALLOWED
        path = f"/ws/restaurants/{a.id}/branches/{a.main.id}/"
        assert await closed_with(socket(path, {})) == NOT_ALLOWED
        path = f"/ws/public/{a.restaurant.slug}/session/"
        assert await closed_with(socket(path, {})) == ENDED

    async def test_taking_away_access_closes_the_socket(self, a):
        do = database_sync_to_async
        waiter, owner = await do(Staff)(a.waiter, a), await do(Staff)(a.owner, a)
        ws = staff_socket(waiter, a.main)
        assert (await ws.connect())[0]
        member = a.waiter_membership.id
        assert (await do(owner.post)(f"members/{member}/suspend/")).status_code == 200
        message = await ws.receive_output()
        assert (message["type"], message["code"]) == ("websocket.close", NOT_ALLOWED)

    async def test_signing_out_closes_the_socket(self, a, monkeypatch):
        monkeypatch.setattr(LiveConsumer, "check_every", 0.2)
        do = database_sync_to_async
        waiter = await do(Staff)(a.waiter, a)
        ws = staff_socket(waiter, a.main)
        assert (await ws.connect())[0]
        assert (await do(waiter.browser.post)("/auth/logout/")).status_code == 204
        message = await ws.receive_output(timeout=5)
        assert (message["type"], message["code"]) == ("websocket.close", NOT_ALLOWED)

    async def test_leaving_closes_the_guests_socket(self, a):
        do = database_sync_to_async
        shop = await do(set_up)(a)
        guest, waiter = await do(Guest)(shop), await do(Staff)(a.waiter, a)
        ws = socket(f"/ws/public/{shop.restaurant.slug}/session/", guest.browser.client.cookies)
        assert (await ws.connect())[0]
        [visit] = await do(waiter.see)("sessions/")
        await do(waiter.do)(f"sessions/{visit['id']}/close/")
        assert (await ws.receive_json_from())["type"] == "session.closed"
        assert (await ws.receive_output())["code"] == ENDED

    async def test_an_undone_change_is_never_announced(self, a):
        do = database_sync_to_async
        shop = await do(set_up)(a)
        guest = await do(Guest)(shop)
        ws = socket(f"/ws/public/{shop.restaurant.slug}/session/", guest.browser.client.cookies)
        assert (await ws.connect())[0]
        assert (await do(guest.order)()).status_code == 409
        assert await ws.receive_nothing()
        await ws.disconnect()


def test_a_broken_connection_to_redis_does_not_lose_orders(
    shop, monkeypatch, django_capture_on_commit_callbacks
):
    class Broken:
        async def group_send(self, group, message):
            raise ConnectionError

    monkeypatch.setattr("apps.core.live.get_channel_layer", Broken)
    guest = Guest(shop)
    guest.add(shop.tea)
    with django_capture_on_commit_callbacks(execute=True):
        assert guest.order().status_code == 201


# --- ordering from elsewhere, to pick up ---------------------------------------------------

ALWAYS = {day: [["00:00", "23:59"]] for day in DAYS}
CONTACT = {"name": "Asha Rai", "phone": "+977 9800000000"}


def offer_pickup(tenant, **changes):
    with tenant_context(tenant.id):
        fields = {"accepts_pickup": True, "opening_hours": ALWAYS} | changes
        Branch.objects.filter(id=tenant.main.id).update(**fields)


class Pickup(Guest):
    def __init__(self, tenant, user):
        self.tenant, self.browser = tenant, sign_in(user) if user else Browser()
        self.base = f"/public/{tenant.restaurant.slug}"
        self.joined = self.post("pickup/", CONTACT | {"branch_id": str(tenant.main.id)})


@pytest.fixture
def asha(db):
    return make_user("asha")


class TestPickup:
    def test_full_path(self, shop, asha, cook, waiter):
        offer_pickup(shop)
        guest = Pickup(shop, asha)
        assert guest.joined.status_code == 201
        assert waiter.see("sessions/") == []  # Still choosing.
        guest.add(shop.tea, quantity=2)
        assert guest.order().json()["kind"] == "pickup"
        [ticket] = cook.see("kitchen/")
        assert (ticket["kind"], ticket["table"]) == ("pickup", "Asha Rai")
        [visit] = waiter.see("sessions/")
        assert (visit["contact_phone"], visit["table_id"]) == (CONTACT["phone"], None)
        boss = Staff(shop.manager, shop)
        move = {"table_id": str(shop.tables[0].id)}
        assert code(boss.do(f"sessions/{visit['id']}/transfer/", move)) == "pickup"
        cook.do(f"kitchen/orders/{ticket['id']}/ready/")
        waiter.do(f"orders/{ticket['id']}/serve/")
        settle(shop, visit["id"])
        assert waiter.do(f"sessions/{visit['id']}/close/").status_code == 204
        [past] = guest.browser.get("/account/visits/").json()["results"]
        assert (past["restaurant"], past["total"], past["is_open"]) == (
            "Restaurant a",
            "121.00",
            False,
        )

    def test_needs_an_account_and_an_open_branch(self, shop, asha):
        assert code(Pickup(shop, asha).joined) == "no_pickup"
        offer_pickup(shop)
        assert Pickup(shop, None).joined.status_code == 401
        guest = Pickup(shop, asha)
        guest.add(shop.tea)
        offer_pickup(shop, opening_hours={})
        assert code(Pickup(shop, asha).joined) == "closed"
        assert code(guest.order()) == "closed"  # It closed while they were choosing.

    @pytest.mark.parametrize("phone", ["", "call me", "123", "1" * 21])
    def test_the_phone_number_must_look_like_one(self, shop, asha, phone):
        offer_pickup(shop)
        data = CONTACT | {"phone": phone, "branch_id": str(shop.main.id)}
        response = sign_in(asha).post(f"/public/{shop.restaurant.slug}/pickup/", data)
        assert response.status_code == 400

    def test_unfinished_ones_are_deleted(self, shop, asha):
        offer_pickup(shop)
        Pickup(shop, asha)
        with tenant_context(shop.id):
            TableSession.objects.update(opened_at=timezone.now() - timezone.timedelta(days=2))
        call_command("housekeeping")
        with tenant_context(shop.id):
            assert not TableSession.objects.exists()


def test_own_visits_are_only_ones_own(shop, b, asha):
    set_up(b)
    for tenant in (shop, b):
        guest = Guest(tenant, browser=sign_in(asha))
        guest.add(tenant.tea)
        guest.order()
    other = Guest(shop, "Other", browser=sign_in(make_user("other")), table=1)
    other.add(shop.tea)
    other.order()
    mine = sign_in(asha).get("/account/visits/").json()["results"]
    assert {v["restaurant"] for v in mine} == {"Restaurant a", "Restaurant b"}
    assert len(mine) == 2
    assert Browser().get("/account/visits/").status_code == 401


def test_how_the_day_is_going(shop, ordered, cook, waiter):
    late = Guest(shop, table=1)
    late.add(shop.tea, quantity=5)
    late.order()
    elsewhere = Guest(shop, table=2)
    elsewhere.add(shop.tea)
    elsewhere.order()
    gone = Guest(shop, "Gone", table=1)
    gone.add(shop.tea)
    order = gone.order().json()["orders"][0]
    waiter.do(f"orders/{order['id']}/cancel/")
    cook.do(f"kitchen/orders/{first(ordered)['id']}/ready/")
    day = waiter.get(f"{waiter.here}/today/").json()
    assert (day["orders"], day["open_orders"], day["visits"]) == (2, 2, 2)
    assert (day["ordered_value"], day["minutes_to_ready"]) == ("762.50", 0)
    assert (day["tables"], day["tables_taken"]) == (2, 2)
    assert day["dishes"] == [{"name": "Tea", "quantity": 5}, {"name": "Momo", "quantity": 2}]
    assert sum(hour["orders"] for hour in day["hours"]) == 2
    assert day["hours"][0]["hour"] == 4 and len(day["hours"]) == 24
    assert cook.get(f"{cook.here}/today/").status_code == 403
