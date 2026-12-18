"""Bills, payments and refunds. Above all: no money appears, disappears or counts twice."""

import threading
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.billing import services
from apps.billing.models import (
    Bill,
    BillingSettings,
    Coupon,
    Discount,
    Payment,
    PaymentEvent,
    Refund,
    SimulatedCharge,
)
from apps.billing.providers import Checked, Outcome
from apps.billing.providers.simulated import SimulatedProvider
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch

from .conftest import Browser, run_jobs
from .test_orders import Guest, Staff, first, person, set_up
from .test_restaurant_access import P, code


@pytest.fixture
def shop(a):
    return set_up(a)


@pytest.fixture
def cashier(shop):
    return person(
        shop,
        "cashier",
        P.ORDER_VIEW,
        P.ORDER_UPDATE,
        P.BILL_VIEW,
        P.BILL_MANAGE,
        P.PAYMENT_RECORD,
        P.DISCOUNT_APPLY,
        P.REFUND_CREATE,
    )


def rules(tenant, **fields):
    with tenant_context(tenant.id):
        row = BillingSettings.current()
        for name, value in fields.items():
            setattr(row, name, value)
        row.save()


@pytest.fixture
def table(shop):
    """Asha ordered two fried momo (460.00), Bina one tea (60.50)."""
    asha, bina = Guest(shop, "Asha"), Guest(shop, "Bina")
    asha.add(shop.momo, shop.fried, quantity=2)
    bina.add(shop.tea)
    bina.order()
    return asha, bina


def key(value=None):
    return {"Idempotency-Key": value or uuid.uuid4().hex}


def visit_of(staff):
    return staff.see("sessions/")[0]["id"]


def make_bill(staff, picks=None):
    data = {} if picks is None else {"items": picks}
    return staff.do(f"sessions/{visit_of(staff)}/bills/", data)


def pay(staff, bill, amount, method="cash", k=None, **more):
    data = {"method": method, "amount": amount} | more
    return staff.do(f"bills/{bill['id']}/payments/", data, **key(k))


class TestSums:
    @pytest.mark.parametrize(
        ("settings", "expected"),
        [
            ({}, ("0.00", "0.00", "520.50")),
            ({"tax_rate": 13}, ("0.00", "67.67", "588.17")),  # 67.665 is rounded up.
            ({"service_charge_rate": 10}, ("52.05", "0.00", "572.55")),
            ({"tax_rate": 13, "service_charge_rate": 10}, ("52.05", "74.43", "646.98")),
            (
                {"tax_rate": 13, "service_charge_rate": 10, "prices_include_tax": True},
                ("52.05", "65.87", "572.55"),
            ),
        ],
    )
    def test_service_charge_and_tax(self, shop, cashier, table, settings, expected):
        rules(shop, **settings)
        bill = make_bill(cashier).json()
        assert bill["subtotal"] == "520.50"
        assert (bill["service_charge"], bill["tax"], bill["total"]) == expected

    def test_a_bill_keeps_the_rates_it_was_made_with(self, shop, cashier, table):
        rules(shop, tax_rate=13)
        bill = make_bill(cashier).json()
        rules(shop, tax_rate=50)
        assert pay(cashier, bill, "588.17").json()["status"] == "paid"

    def test_discounts_come_before_charges_and_never_below_zero(self, shop, cashier, table):
        rules(shop, tax_rate=10)
        with tenant_context(shop.id):
            ids = [
                Discount.objects.create(restaurant=shop.restaurant, name=n, kind=k, value=v).id
                for n, k, v in (("Ten", "percent", 10), ("Flat", "amount", 1000))
            ]
        bill = make_bill(cashier).json()
        path = f"bills/{bill['id']}/reductions/"
        after = cashier.do(path, {"discount_id": str(ids[0])}).json()
        assert (after["discount"], after["tax"], after["total"]) == ("52.05", "46.85", "515.30")
        assert code(cashier.do(path, {"discount_id": str(ids[0])})) == "already_applied"
        removed = cashier.do(f"{path}{after['reductions'][0]['id']}/remove/").json()
        assert removed["total"] == "572.55"
        free = cashier.do(path, {"discount_id": str(ids[1])}).json()
        assert (free["total"], free["status"]) == ("0.00", "paid")


class TestSplitting:
    def test_by_dish(self, shop, cashier, table):
        items = {i["name"]: i["id"] for i in first(table[0])["items"]}
        one = make_bill(cashier, [{"order_item_id": items["Momo"], "quantity": 1}]).json()
        assert one["total"] == "230.00"
        left = cashier.get(f"{cashier.here}/sessions/{visit_of(cashier)}/bills/").json()
        assert {(i["name"], i["quantity"]) for i in left["unbilled"]} == {("Momo", 1), ("Tea", 1)}
        assert left["unpaid"] == "520.50"
        too_many = make_bill(cashier, [{"order_item_id": items["Momo"], "quantity": 2}])
        assert code(too_many) == "billed"
        assert make_bill(cashier).json()["total"] == "290.50"
        assert code(make_bill(cashier)) == "nothing_to_bill"

    def test_by_amount_or_equally(self, shop, cashier, table):
        bill = make_bill(cashier).json()
        pay(cashier, bill, "173.50")
        second = pay(cashier, bill, "173.50", "card").json()
        assert (second["status"], second["outstanding"]) == ("open", "173.50")
        assert pay(cashier, bill, "173.51").status_code == 400
        last = pay(cashier, bill, "173.50", tendered="200.00").json()
        assert (last["status"], last["outstanding"], last["paid"]) == ("paid", "0.00", "520.50")
        assert code(pay(cashier, bill, "1.00")) == "wrong_status"

    def test_each_guest_their_own(self, shop, table):
        asha, bina = table
        seen = bina.browser.get(f"{bina.base}/bills/").json()
        assert (seen["mine"], seen["unpaid"]) == ("60.50", "520.50")
        assert bina.post("bills/", {"scope": "mine"}).json()["bills"][0]["total"] == "60.50"
        assert code(bina.post("bills/", {"scope": "mine"})) == "nothing_to_bill"
        both = asha.post("bills/", {"scope": "all"}).json()["bills"]
        assert [bill["total"] for bill in both] == ["60.50", "460.00"]


class TestBillsAndOrders:
    def test_a_billed_dish_cannot_change(self, shop, cashier, table):
        asha, _ = table
        order = first(asha)
        momo = next(i for i in order["items"] if i["name"] == "Momo")
        bill = make_bill(cashier).json()
        change = {"quantity": 1, "note": "", "version": order["version"]}
        assert code(asha.put(f"order-items/{momo['id']}/", change)) == "billed"
        assert code(asha.post(f"order-items/{momo['id']}/cancel/")) == "billed"
        assert code(cashier.do(f"orders/{order['id']}/cancel/", {"reason": "x"})) == "billed"
        assert cashier.do(f"bills/{bill['id']}/void/").status_code == 400
        voided = cashier.do(f"bills/{bill['id']}/void/", {"reason": "Wrong table"}).json()
        assert (voided["status"], voided["outstanding"]) == ("void", "0.00")
        assert asha.put(f"order-items/{momo['id']}/", change).status_code == 200
        again = make_bill(cashier).json()
        assert (again["number"], again["total"]) == (bill["number"] + 1, "290.50")
        with tenant_context(shop.id):
            entry = AuditLog.objects.get(action="bill.voided")
        assert entry.details == {"number": "1", "reason": "Wrong table"}

    def test_guests_do_not_leave_without_paying(self, shop, cashier, table):
        waiter = Staff(shop.waiter, shop)
        visit = visit_of(cashier)
        order = first(table[0])["id"]
        chef = person(shop, "chef", P.KITCHEN_VIEW, P.KITCHEN_UPDATE)
        chef.do(f"kitchen/orders/{order}/ready/")
        waiter.do(f"orders/{order}/serve/")
        assert code(waiter.do(f"sessions/{visit}/close/")) == "unpaid"
        # A waiter cannot decide to let it go, not even with a reason.
        assert code(waiter.do(f"sessions/{visit}/close/", {"reason": "ran away"})) == "unpaid"
        assert table[0].see().status_code == 200
        closed = cashier.do(f"sessions/{visit}/close/", {"reason": "They ran away"})
        assert closed.status_code == 204
        with tenant_context(shop.id):
            entry = AuditLog.objects.get(action="visit.left_unpaid")
        assert entry.details == {"amount": "520.50", "reason": "They ran away"}


class TestTakingMoney:
    def test_a_repeated_request_records_one_payment(self, shop, cashier, table):
        bill = make_bill(cashier).json()
        answers = [pay(cashier, bill, "100.00", k="the-same-key") for _ in range(2)]
        assert answers[0].json() == answers[1].json()
        assert answers[0].json()["paid"] == "100.00"
        assert code(pay(cashier, bill, "200.00", k="the-same-key")) == "key_reused"

    def test_change_is_worked_out_from_what_was_handed_over(self, cashier, table):
        bill = make_bill(cashier).json()
        assert pay(cashier, bill, "520.50", tendered="500.00").status_code == 400
        [payment] = pay(cashier, bill, "520.50", tendered="1000.00").json()["payments"]
        assert (payment["amount"], payment["tendered"]) == ("520.50", "1000.00")

    @pytest.mark.parametrize("amount", ["0", "-5", "0.001", "much"])
    def test_amounts_must_make_sense(self, cashier, table, amount):
        assert pay(cashier, make_bill(cashier).json(), amount).status_code == 400

    def test_refunds(self, shop, cashier, table):
        bill = make_bill(cashier).json()
        [payment] = pay(cashier, bill, "520.50").json()["payments"]
        path = f"payments/{payment['id']}/refund/"
        data = {"amount": "60.50", "reason": "Cold tea"}
        once = cashier.do(path, data, **key("refund-key"))
        assert once.json()["payments"][0]["refunded"] == "60.50"
        cashier.do(path, data, **key("refund-key"))
        assert cashier.do(path, {"amount": "460.01", "reason": "x"}, **key()).status_code == 400
        rest = cashier.do(path, {"amount": "460.00", "reason": "x"}, **key()).json()
        assert (rest["payments"][0]["refunded"], rest["status"]) == ("520.50", "paid")
        with tenant_context(shop.id):
            assert AuditLog.objects.filter(action="payment.refunded").count() == 2
            assert Payment.objects.get().status == "verified"

    def test_history_cannot_be_rewritten(self, shop, cashier, table):
        bill = make_bill(cashier).json()
        [payment] = pay(cashier, bill, "520.50").json()["payments"]
        cashier.do(f"payments/{payment['id']}/refund/", {"amount": "1", "reason": "x"}, **key())
        with tenant_context(shop.id):
            for rows in (PaymentEvent.objects, Refund.objects):
                with pytest.raises(DatabaseError), transaction.atomic():
                    rows.all().delete()

    def test_another_branch_cannot_touch_it(self, shop, cashier, table):
        bill = make_bill(cashier).json()
        boss = Staff(shop.head_manager, shop, shop.second)
        assert boss.do(f"bills/{bill['id']}/void/", {"reason": "x"}).status_code == 404
        assert pay(boss, bill, "1.00").status_code == 404
        assert boss.get(f"{boss.here}/bills/{bill['id']}/").status_code == 404


@pytest.mark.django_db(transaction=True)
def test_two_cashiers_take_the_last_amount_at_once(a):
    shop = set_up(a)
    guest = Guest(shop)
    guest.add(shop.tea)
    guest.order()
    cashiers = [Staff(shop.owner, shop), Staff(shop.manager, shop)]
    bill = make_bill(cashiers[0]).json()
    codes = []

    def take(staff):
        try:
            codes.append(pay(staff, bill, "60.50").status_code)
        finally:
            connection.close()

    threads = [threading.Thread(target=take, args=(staff,)) for staff in cashiers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(codes) == [201, 409]
    with tenant_context(shop.id):
        assert Payment.objects.count() == 1


class TestCoupons:
    @pytest.fixture
    def coupon(self, shop):
        with tenant_context(shop.id):
            return Coupon.objects.create(
                restaurant=shop.restaurant,
                code="DASHAIN",
                name="Dashain",
                kind="percent",
                value=20,
                minimum=500,
                usage_limit=1,
            )

    def use(self, guest, value="dashain"):
        bill = guest.post("bills/", {"scope": "all"}).json()["bills"][0]
        return guest.post(f"bills/{bill['id']}/coupon/", {"code": value})

    def test_a_guest_enters_a_code(self, shop, table, coupon):
        bill = self.use(table[0]).json()["bills"][0]
        assert (bill["discount"], bill["total"]) == ("104.10", "416.40")

    def test_only_as_often_as_allowed(self, shop, table, coupon):
        self.use(table[0])
        other = Guest(shop, table=1)
        other.add(shop.momo, shop.steamed, quantity=5)
        other.order()
        assert self.use(other).status_code == 400

    @pytest.mark.parametrize(
        "change",
        [
            {"minimum": 600},
            {"is_archived": True},
            {"valid_until": "2020-01-01"},
            {"valid_from": "2099-01-01"},
            {"usage_limit": 0},
        ],
    )
    def test_reasons_to_refuse(self, shop, table, coupon, change):
        with tenant_context(shop.id):
            Coupon.objects.update(**change)
        assert self.use(table[0]).status_code == 400

    def test_another_restaurants_code(self, b, table, coupon):
        set_up(b)
        guest = Guest(b)
        guest.add(b.momo, b.steamed, quantity=5)
        guest.order()
        assert self.use(guest).status_code == 400

    def test_owner_manages_them(self, shop):
        owner = Staff(shop.owner, shop)
        data = {"code": "new-1", "name": "New", "kind": "percent", "value": "101"}
        assert owner.post("coupons/", data).status_code == 400
        made = owner.post("coupons/", data | {"value": "15"}).json()
        assert (made["code"], made["used"]) == ("NEW-1", 0)
        assert code(owner.post("coupons/", data | {"value": "5"})) == "duplicate"
        assert Staff(shop.manager, shop).post("coupons/", data).status_code == 403


class Online:
    """A guest paying with the pretend company."""

    def __init__(self, shop, guest):
        rules(shop, demo_payments=True)
        self.shop, self.guest = shop, guest
        self.bill = guest.post("bills/", {"scope": "all"}).json()["bills"][0]

    def start(self, amount=None, k=None):
        data = {"provider": "simulated"} | ({"amount": amount} if amount else {})
        return self.guest.post(f"bills/{self.bill['id']}/payments/", data, **key(k))

    def decide(self, started, outcome):
        reference = started["pay_url"].rsplit("/", 1)[1]
        return Browser().post(f"/simulated-payments/{reference}/", {"outcome": outcome})

    def status(self, started):
        path = f"{self.guest.base}/payments/{started['payment_id']}/"
        return Browser().get(path).json()["status"]

    def current(self):
        return self.guest.browser.get(f"{self.guest.base}/bills/").json()["bills"][0]

    def payment(self):
        with tenant_context(self.shop.id):
            return Payment.objects.latest("id")


@pytest.fixture
def online(shop, table):
    return Online(shop, table[0])


class TestPayingOnline:
    def test_full_path_and_it_never_hides_that_it_is_pretend(self, shop, online):
        started = online.start().json()
        assert started["pay_url"].startswith("http://localhost:5173/simulated-payment/")
        assert online.status(started) == "pending"
        online.decide(started, "paid")
        assert online.current()["status"] == "open"  # Nobody asked the company yet.
        assert online.status(started) == "verified"
        bill = online.current()
        assert (bill["status"], bill["is_simulated"]) == ("paid", True)
        receipt = Browser().get(f"{online.guest.base}/receipts/{bill['receipt_token']}/").json()
        assert receipt["bill"]["is_simulated"] is True
        assert receipt["bill"]["payments"][0]["is_simulated"] is True

    def test_coming_back_proves_nothing(self, online):
        """Whatever address or parameters the browser returns with."""
        started = online.start().json()
        path = f"{online.guest.base}/payments/{started['payment_id']}/"
        forged = f"{path}?status=Completed&amount=52050&data=eyJzdGF0dXMiOiJDT01QTEVURSJ9"
        assert Browser().get(forged).json()["status"] == "pending"
        assert online.current()["paid"] == "0.00"

    def test_checking_often_counts_once(self, shop, online):
        started = online.start().json()
        online.decide(started, "paid")
        assert {online.status(started) for _ in range(4)} == {"verified"}
        assert online.current()["paid"] == "520.50"
        with tenant_context(shop.id):
            assert PaymentEvent.objects.filter(type="verified").count() == 1

    def test_the_job_notices_when_the_customer_closed_the_page(self, shop, online, monkeypatch):
        monkeypatch.setattr("apps.billing.tasks.RECHECK_AFTER", [timedelta(0)] * 2)
        started = online.start().json()
        online.decide(started, "paid")
        run_jobs()
        assert online.current()["status"] == "paid"

    def test_the_command_makes_up_for_lost_jobs(self, online):
        started = online.start().json()
        online.decide(started, "paid")
        call_command("check_payments")
        assert online.current()["status"] == "paid"

    @pytest.mark.parametrize(
        "answer",
        [
            Checked(Outcome.PAID, Decimal("1.00"), "NPR"),
            Checked(Outcome.PAID, Decimal("520.50"), "USD"),
            Checked(Outcome.PAID, None, ""),
        ],
    )
    def test_a_wrong_amount_is_not_a_payment(self, shop, online, monkeypatch, answer):
        started = online.start().json()
        monkeypatch.setattr(SimulatedProvider, "check", lambda self, reference: answer)
        assert online.status(started) == "failed"
        assert online.current()["paid"] == "0.00"
        with tenant_context(shop.id):
            assert PaymentEvent.objects.filter(type="mismatch").exists()

    def test_refused_and_then_tried_again(self, online):
        started = online.start().json()
        online.decide(started, "refused")
        assert online.status(started) == "failed"
        assert code(online.decide(started, "paid")) == "already_decided"
        second = online.start().json()
        online.decide(second, "paid")
        assert online.status(second) == "verified"

    def test_late_money_still_counts(self, shop, online):
        started = online.start().json()
        with tenant_context(shop.id):
            Payment.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        assert online.status(started) == "expired"
        online.decide(started, "paid")
        assert online.status(started) == "verified"
        assert online.current()["status"] == "paid"

    def test_late_money_on_a_paid_bill_shows_as_too_much(self, shop, online, cashier):
        started = online.start().json()
        pay(cashier, online.bill, "520.50")
        online.decide(started, "paid")
        assert online.status(started) == "verified"
        assert online.current()["outstanding"] == "-520.50"

    def test_the_same_start_twice_is_one_payment(self, shop, online):
        assert online.start(k="the-same-key").status_code == 201
        assert code(online.start(k="the-same-key")) == "payment_begun"
        with tenant_context(shop.id):
            assert Payment.objects.count() == 1
        assert SimulatedCharge.objects.count() == 1

    def test_two_friends_cannot_pay_the_same_part(self, online, table):
        assert online.start("300.00").status_code == 201
        other = Online.__new__(Online)
        other.shop, other.guest, other.bill = online.shop, table[1], online.bill
        assert code(other.start("300.00")) == "amount_taken"
        assert other.start().json()
        assert other.payment().amount == Decimal("220.50")

    def test_a_bill_being_paid_cannot_change(self, shop, online, cashier):
        online.start()
        refused = cashier.do(f"bills/{online.bill['id']}/void/", {"reason": "x"})
        assert code(refused) == "payment_begun"

    def test_only_where_it_is_switched_on(self, shop, online, settings):
        seen = online.guest.browser.get(f"{online.guest.base}/bills/").json()
        assert [p["is_simulated"] for p in seen["providers"]] == [True]
        rules(shop, demo_payments=False)
        assert online.start().status_code == 400
        rules(shop, demo_payments=True)
        started = online.start().json()
        settings.ALLOW_SIMULATED_PAYMENTS = False  # As in production.
        assert online.start().status_code == 400
        assert online.decide(started, "paid").status_code == 404

    def test_nobody_pays_for_another_table(self, shop, online):
        stranger = Guest(shop, "Stranger", table=1)
        path = f"bills/{online.bill['id']}/payments/"
        assert stranger.post(path, {"provider": "simulated"}, **key()).status_code == 404

    def test_the_company_being_down_leaves_nothing_paid(self, shop, online, monkeypatch):
        def down(self, **kwargs):
            raise ConnectionError

        monkeypatch.setattr(SimulatedProvider, "start", down)
        online.guest.browser.client.raise_request_exception = False
        assert online.start().status_code == 500
        assert online.payment().status == "created"
        assert online.current()["payments"] == []


@pytest.mark.django_db(transaction=True)
def test_many_checks_at_once_settle_once(a):
    shop = set_up(a)
    guest = Guest(shop)
    guest.add(shop.tea)
    guest.order()
    online = Online(shop, guest)
    started = online.start().json()
    online.decide(started, "paid")
    results = []

    def check():
        try:
            results.append(services.verify(shop.id, started["payment_id"]))
        finally:
            connection.close()

    threads = [threading.Thread(target=check) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == ["verified"] * 6
    with tenant_context(shop.id):
        assert PaymentEvent.objects.filter(type="verified").count() == 1
        assert Bill.objects.get().status == "paid"


class TestReceipts:
    def test_anyone_with_the_link_sees_it_and_no_more(self, shop, b, cashier, table):
        rules(shop, legal_name="Himal Pvt. Ltd.", tax_number="123456789", footer="Come again")
        with tenant_context(shop.id):
            Branch.objects.filter(id=shop.main.id).update(address="Thamel")
        bill = make_bill(cashier).json()
        pay(cashier, bill, "520.50")
        path = f"/receipts/{bill['receipt_token']}/"
        receipt = Browser().get(f"/public/restaurant-a{path}").json()
        assert receipt["legal_name"] == "Himal Pvt. Ltd."
        assert (receipt["address"], receipt["bill"]["paid"]) == ("Thamel", "520.50")
        assert Browser().get(f"/public/restaurant-b{path}").status_code == 404
        assert Browser().get("/public/restaurant-a/receipts/guess/").status_code == 404
