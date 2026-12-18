"""Stock, purchases, shifts, tasks, shift reports, expenses and pay."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.inventory.models import (
    Ingredient,
    RecipeLine,
    StockLevel,
    StockMovement,
    Supplier,
)
from apps.notifications.models import Notification
from apps.tenancy.context import tenant_context
from apps.workforce.models import SalaryPayment, ShiftReport

from .test_billing import Online, key, pay
from .test_orders import Guest, Staff, first, person, set_up
from .test_restaurant_access import P, code, make_member, make_role


@pytest.fixture
def shop(a):
    """The restaurant of the ordering tests, with flour, chicken and cheese."""
    set_up(a)
    owner = {"restaurant": a.restaurant}
    with tenant_context(a.id):
        a.flour = Ingredient.objects.create(**owner, name="Flour", unit="g")
        a.chicken = Ingredient.objects.create(**owner, name="Chicken", unit="g")
        a.oil = Ingredient.objects.create(**owner, name="Oil", unit="ml")
        for item, ingredient, quantity in ((a.momo, a.flour, 100), (a.momo, a.chicken, 120)):
            RecipeLine.objects.create(**owner, item=item, ingredient=ingredient, quantity=quantity)
        RecipeLine.objects.create(**owner, option=a.fried, ingredient=a.oil, quantity="50.5")
    return a


@pytest.fixture
def owner(shop):
    return Staff(shop.owner, shop)


@pytest.fixture
def cook(shop):
    return person(shop, "cook", P.KITCHEN_VIEW, P.KITCHEN_UPDATE, P.STOCK_VIEW)


def stock(tenant, branch=None):
    with tenant_context(tenant.id):
        rows = StockLevel.objects.filter(branch=branch or tenant.main).select_related("ingredient")
        return {row.ingredient.name: row.quantity for row in rows}


def set_stock(staff, ingredient, quantity, limit=None):
    staff.do(f"stock/{ingredient.id}/change/", {"kind": "count", "quantity": quantity})
    if limit is not None:
        staff.do(f"stock/{ingredient.id}/limit/", {"low_stock_at": limit})


def order_momo(tenant, quantity=2, table=0):
    guest = Guest(tenant, table=table)
    guest.add(tenant.momo, tenant.fried, quantity=quantity)
    guest.order()
    return first(guest)


class TestStock:
    def test_cooking_uses_it_up_once(self, shop, owner, cook):
        for ingredient in (shop.flour, shop.chicken, shop.oil):
            set_stock(owner, ingredient, 1000)
        order = order_momo(shop)
        assert stock(shop)["Flour"] == 1000  # Nothing yet: it can still be changed.
        cook.do(f"kitchen/orders/{order['id']}/start/")
        used = {"Flour": 800, "Chicken": 760, "Oil": 899}
        assert stock(shop) == used
        cook.do(f"kitchen/orders/{order['id']}/ready/")
        item = order["items"][0]["id"]
        cook.do(f"kitchen/items/{item}/undo/")
        cook.do(f"kitchen/items/{item}/ready/")
        assert stock(shop) == used
        assert stock(shop, shop.second) == {}

    def test_ready_without_start_also_counts(self, shop, owner, cook):
        order = order_momo(shop, 1)
        cook.do(f"kitchen/orders/{order['id']}/ready/")
        assert stock(shop)["Flour"] == -100  # A wrong number never stops the kitchen.

    def test_a_dish_cancelled_in_time_uses_nothing(self, shop, owner):
        order = order_momo(shop)
        owner.do(f"orders/{order['id']}/cancel/")
        assert stock(shop) == {}

    def test_counting_and_waste(self, shop, owner):
        set_stock(owner, shop.flour, "500.250")
        path = f"stock/{shop.flour.id}/change/"
        assert owner.do(path, {"kind": "waste", "quantity": "0.25"}).status_code == 400
        owner.do(path, {"kind": "waste", "quantity": "0.25", "note": "Wet bag"})
        assert stock(shop)["Flour"] == 500
        set_stock(owner, shop.flour, 500)  # The same number is no movement.
        rows = owner.see("stock/movements/")
        assert [(r["reason"], r["change"], r["balance"]) for r in rows] == [
            ("waste", "-0.250", "500.000"),
            ("count", "500.250", "500.250"),
        ]
        assert owner.do(path, {"kind": "count", "quantity": "-1"}).status_code == 400

    def test_low_stock_is_told_once_to_those_who_look_after_it(self, shop, owner, cook):
        waiter = Staff(shop.waiter, shop)
        set_stock(owner, shop.chicken, 400, limit=200)
        for table in (0, 1):
            order = order_momo(shop, 1, table)
            cook.do(f"kitchen/orders/{order['id']}/start/")
        for staff, unread in ((owner, 1), (cook, 1), (waiter, 0)):
            assert staff.get("notifications/").json()["unread"] == unread
        note = cook.get("notifications/").json()["results"][0]
        assert (note["type"], note["data"]["ingredient"]) == ("stock.low", "Chicken")
        assert note["data"]["left"] == "160 g"
        assert next(r for r in cook.see("stock/") if r["name"] == "Chicken")["is_low"] is True
        cook.post("notifications/")
        assert cook.get("notifications/").json()["unread"] == 0
        assert owner.get("notifications/").json()["unread"] == 1

    def test_history_cannot_be_rewritten(self, shop, owner):
        set_stock(owner, shop.flour, 5)
        with pytest.raises(DatabaseError), tenant_context(shop.id):
            StockMovement.objects.update(change=0)

    def test_recipes_are_edited_as_a_whole(self, shop, owner):
        path = f"recipes/{shop.momo.id}/"
        recipe = owner.get(path).json()
        assert {x["quantity"] for x in recipe["lines"]} == {"100.000", "120.000"}
        line = {"ingredient_id": str(shop.flour.id), "quantity": "90"}
        options = [{"option_id": str(shop.steamed.id), "lines": [line]}]
        after = owner.put(path, {"lines": [line], "options": options}).json()
        assert [x["quantity"] for x in after["lines"]] == ["90.000"]
        assert {o["name"]: len(o["lines"]) for o in after["options"]} == {"Steamed": 1, "Fried": 1}
        assert owner.put(path, {"lines": [line, line]}).status_code == 400
        assert owner.put(path, {"lines": [line | {"quantity": "0"}]}).status_code == 400

    def test_another_restaurants_ingredient(self, shop, b):
        set_up(b)
        theirs = Staff(b.owner, b)
        line = {"ingredient_id": str(shop.flour.id), "quantity": "1"}
        assert theirs.put(f"recipes/{b.momo.id}/", {"lines": [line]}).status_code == 400
        change = {"kind": "count", "quantity": "1"}
        assert theirs.do(f"stock/{shop.flour.id}/change/", change).status_code == 404


class TestPurchases:
    @pytest.fixture
    def supplier(self, shop):
        with tenant_context(shop.id):
            return Supplier.objects.create(restaurant=shop.restaurant, name="Bazaar")

    def data(self, shop, supplier, **more):
        lines = [
            {"ingredient_id": str(shop.flour.id), "quantity": "1000", "unit_cost": "0.09"},
            {"ingredient_id": str(shop.oil.id), "quantity": "2.5", "unit_cost": "0.33"},
        ]
        return {"supplier_id": str(supplier.id), "lines": lines} | more

    def test_goods_count_when_they_arrive(self, shop, owner, supplier):
        made = owner.do("purchases/", self.data(shop, supplier)).json()
        assert (made["status"], made["total"]) == ("ordered", "90.83")  # 90.825, rounded up.
        assert stock(shop) == {}
        path = f"purchases/{made['id']}"
        assert owner.do(f"{path}/receive/").json()["status"] == "received"
        assert stock(shop) == {"Flour": 1000, "Oil": Decimal("2.500")}
        for step in ("receive", "cancel"):
            assert code(owner.do(f"{path}/{step}/")) == "wrong_status"
        assert stock(shop)["Flour"] == 1000

    def test_cancelled(self, shop, owner, supplier):
        made = owner.do("purchases/", self.data(shop, supplier)).json()
        assert owner.do(f"purchases/{made['id']}/cancel/").json()["status"] == "cancelled"
        assert code(owner.do(f"purchases/{made['id']}/receive/")) == "wrong_status"

    def test_needs_lines(self, shop, owner, supplier):
        assert owner.do("purchases/", self.data(shop, supplier, lines=[])).status_code == 400

    def test_stays_in_its_branch(self, shop, owner, supplier):
        made = owner.do("purchases/", self.data(shop, supplier)).json()
        there = Staff(shop.owner, shop, shop.second)
        assert there.do(f"purchases/{made['id']}/receive/").status_code == 404


def moment(hours):
    return (timezone.now() + timedelta(hours=hours)).isoformat()


class TestShiftsAndTasks:
    def shift(self, shop, start=1, end=5, member=None):
        member = member or shop.waiter_membership
        return {"member_id": str(member.id), "starts_at": moment(start), "ends_at": moment(end)}

    def test_planning_and_the_clock(self, shop, owner):
        planned = owner.do("shifts/", self.shift(shop)).json()
        assert planned["member"] == "waiter-a"
        waiter = Staff(shop.waiter, shop)
        [mine] = waiter.get(f"{waiter.here}/my-day/").json()["shifts"]
        clock = f"my-day/shifts/{mine['id']}/clock/"
        assert waiter.do(clock).json()["shifts"][0]["clocked_in_at"]
        assert waiter.do(clock).json()["shifts"][0]["clocked_out_at"]
        assert code(waiter.do(clock)) == "wrong_status"
        assert Staff(shop.manager, shop).do(clock).status_code == 404  # Only one's own.

    def test_shifts_that_make_no_sense(self, shop, owner):
        assert owner.do("shifts/", self.shift(shop, 5, 1)).status_code == 400
        assert owner.do("shifts/", self.shift(shop, 1, 26)).status_code == 400
        owner.do("shifts/", self.shift(shop, 1, 5))
        assert owner.do("shifts/", self.shift(shop, 4, 8)).status_code == 400
        assert owner.do("shifts/", self.shift(shop, 5, 8)).status_code == 201

    def test_only_for_people_of_the_branch(self, shop, owner, b):
        there = Staff(shop.owner, shop, shop.second)
        assert there.do("shifts/", self.shift(shop)).status_code == 400
        assert owner.do("shifts/", self.shift(shop, member=b.waiter_membership)).status_code == 400

    def test_a_week_is_the_branchs_own(self, shop, owner):
        owner.do("shifts/", self.shift(shop))
        today = shop.main.business_day()
        near = owner.see(f"shifts/?first={today}&last={today + timedelta(days=1)}")
        far = owner.see(f"shifts/?first={today + timedelta(days=9)}")
        assert (len(near), far) == (1, [])

    def test_tasks(self, shop, owner):
        mine = {"title": "Polish glasses", "assigned_to_id": str(shop.waiter_membership.id)}
        owner.do("tasks/", mine)
        owner.do("tasks/", {"title": "Water the plants"})
        owner.do("tasks/", {"title": "Count", "assigned_to_id": str(shop.manager_membership.id)})
        waiter = Staff(shop.waiter, shop)
        assert waiter.get("notifications/").json()["results"][0]["data"] == {
            "title": "Polish glasses"
        }
        tasks = waiter.get(f"{waiter.here}/my-day/").json()["tasks"]
        assert {t["title"] for t in tasks} == {"Polish glasses", "Water the plants"}
        for task in tasks:
            waiter.do(f"my-day/tasks/{task['id']}/done/")
        done = {t["title"]: t["done_by"] for t in owner.see("tasks/")}
        assert done == {
            "Polish glasses": "waiter-a",
            "Water the plants": "waiter-a",
            "Count": None,
        }


class TestClosingTheDay:
    def test_the_till_is_compared_with_the_books(self, shop, owner):
        for table, amount, method in ((0, "460.00", "cash"), (1, "460.00", "card")):
            order_momo(shop, 2, table)
            visit = next(s for s in owner.see("sessions/") if s["table"] == str(table + 1))
            bill = owner.do(f"sessions/{visit['id']}/bills/").json()
            [payment] = pay(owner, bill, amount, method).json()["payments"]
        refund = {"amount": "60.00", "reason": "Cold"}
        owner.do(f"payments/{payment['id']}/refund/", refund, **key())
        today = str(shop.main.business_day())
        for amount, till in (("100.00", True), ("35.00", False)):
            data = {"category": "supplies", "amount": amount, "spent_on": today, "from_till": till}
            assert owner.do("expenses/", data).status_code == 201

        day = owner.get(f"{owner.here}/shift-reports/today/").json()
        assert day["report"] is None
        figures = day["figures"]
        assert (figures["cash"], figures["card"], figures["refunds"]) == (
            "460.00",
            "460.00",
            "60.00",
        )
        assert (figures["expenses"], figures["till_expenses"]) == ("135.00", "100.00")
        closed = owner.change(
            "shift-reports/today/", {"opening_cash": "1000", "counted_cash": "1350"}
        ).json()["report"]
        # The refund went back to a card, so the till does not miss it.
        assert (closed["expected_cash"], closed["difference"]) == ("1360.00", "-10.00")
        again = owner.change(
            f"shift-reports/{today}/", {"opening_cash": "1000", "counted_cash": "1360"}
        )
        assert again.json()["report"]["difference"] == "0.00"
        with tenant_context(shop.id):
            assert ShiftReport.objects.count() == 1
            changes = [
                e.details["changes"] for e in AuditLog.objects.filter(target_type="shiftreport")
            ]
        assert ["counted_cash: 1350.00 to 1360.00"] in changes

    def test_pretend_money_is_in_no_sum(self, shop, owner):
        guest = Guest(shop)
        guest.add(shop.tea)
        guest.order()
        online = Online(shop, guest)
        started = online.start().json()
        online.decide(started, "paid")
        assert online.status(started) == "verified"
        figures = owner.get(f"{owner.here}/shift-reports/today/").json()["figures"]
        assert (figures["online"], figures["simulated"]) == ("0.00", "60.50")

    @pytest.mark.parametrize(
        ("day", "status"), [("x", 404), ("2026-13-01", 404), ("2999-01-01", 400)]
    )
    def test_days_that_do_not_exist(self, owner, day, status):
        assert owner.get(f"{owner.here}/shift-reports/{day}/").status_code == status

    def test_managers_yes_waiters_no(self, shop):
        path = "shift-reports/today/"
        manager, waiter = Staff(shop.manager, shop), Staff(shop.waiter, shop)
        assert manager.get(f"{manager.here}/{path}").status_code == 200
        assert waiter.get(f"{waiter.here}/{path}").status_code == 403


class TestPay:
    def test_a_raise_keeps_the_past(self, shop, owner):
        path = f"payroll/{shop.waiter_membership.id}"
        today = timezone.localdate()
        for amount, days in (("20000", -60), ("22000", -5), ("30000", 30)):
            data = {"amount": amount, "period": "month", "starts_on": str(today + timedelta(days))}
            assert owner.post(f"{path}/salary/", data).status_code == 201
        assert code(owner.post(f"{path}/salary/", data)) == "duplicate"
        paid = {
            "amount": "22000",
            "period_start": str(today - timedelta(30)),
            "period_end": str(today),
            "paid_on": str(today),
        }
        assert owner.post(f"{path}/payments/", paid).status_code == 201
        backwards = paid | {"period_end": "2020-01-01"}
        assert owner.post(f"{path}/payments/", backwards).status_code == 400
        rows = {r["full_name"]: r for r in owner.get("payroll/").json()["results"]}
        assert rows["waiter-a"]["salary"]["amount"] == "22000.00"
        assert rows["waiter-a"]["last_payment"]["amount"] == "22000.00"
        assert "owner-a" not in rows
        with pytest.raises(DatabaseError), transaction.atomic(), tenant_context(shop.id):
            SalaryPayment.objects.all().delete()
        with tenant_context(shop.id):
            entries = AuditLog.objects.filter(action__startswith="salary.")
            assert entries.count() == 4
            assert not any("22000" in str(e.details) for e in entries)

    def test_nobody_decides_about_their_own_pay(self, shop):
        role = make_role(shop, "Payroll", [P.SALARY_MANAGE], tier="manager")
        member = make_member(shop, "payer", (role, None))
        payer = Staff(member.user, shop)
        data = {"amount": "99999", "period": "month", "starts_on": "2026-01-01"}
        assert code(payer.post(f"payroll/{member.id}/salary/", data)) == "own_pay"
        other = payer.post(f"payroll/{shop.waiter_membership.id}/salary/", data)
        assert other.status_code == 201


def test_notices_are_private(shop, owner):
    with tenant_context(shop.id):
        Notification.objects.create(
            restaurant=shop.restaurant, membership=shop.waiter_membership, type="x"
        )
    assert owner.get("notifications/").json()["results"] == []
