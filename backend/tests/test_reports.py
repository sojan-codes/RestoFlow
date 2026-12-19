"""Reports: every sum must agree with the bills, payments and purchases it comes from."""

import random
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.db.models import Sum
from django.utils import timezone

from apps.access.models import Membership
from apps.billing.models import Bill, Payment, Refund
from apps.inventory.models import Purchase, Supplier
from apps.orders.models import Order, TableSession
from apps.reports import finance
from apps.reports.models import PlatformDay
from apps.reports.platform import collect
from apps.tenancy.context import tenant_context
from apps.workforce.models import Expense, SalaryPayment, Shift, Task

from .conftest import Browser, sign_in
from .test_billing import cashier, key, make_bill, pay, rules, shop, table
from .test_platform_staff import make_staff
from .test_restaurant_access import Actor, P, make_member, make_role

__all__ = ["cashier", "shop", "table"]  # Fixtures.
D = Decimal


def today(tenant):
    return tenant.main.business_day()


def ask(actor, kind="finance", first=None, last=None, **more):
    day = today(actor.tenant)
    query = {"first": first or day, "last": last or day} | more
    path = f"reports/{kind}/?" + "&".join(f"{k}={v}" for k, v in query.items())
    return actor.get(path)


@pytest.fixture
def owner(shop):
    return Actor(shop.owner, shop)


def spend(tenant, *, goods="120.00", other="80.00", day=None, branch=None):
    branch, day = branch or tenant.main, day or today(tenant)
    here = {"restaurant": tenant.restaurant, "branch": branch}
    with tenant_context(tenant.id):
        me = Membership.objects.get(user=tenant.owner)
        supplier = Supplier.objects.create(
            restaurant=tenant.restaurant, name=f"S{uuid.uuid4().hex}"
        )
        for status in ("received", "ordered", "cancelled"):  # Only the first one counts.
            Purchase.objects.create(
                **here,
                supplier=supplier,
                status=status,
                total=goods,
                created_by=me,
                business_day=day if status == "received" else None,
            )
        Expense.objects.create(**here, category="rent", amount=other, spent_on=day)


class TestFinance:
    def test_the_totals_match_bills_and_payments(self, shop, owner, cashier, table):
        rules(shop, tax_rate=13)
        bill = make_bill(cashier).json()
        assert bill["total"] == "588.17"
        pay(cashier, bill, "300.00")
        pay(cashier, bill, "288.17", method="card")
        with tenant_context(shop.id):
            cash = Payment.objects.get(method="cash")
        back = cashier.do(
            f"payments/{cash.id}/refund/", {"amount": "88.17", "reason": "Cold"}, **key()
        )
        assert back.status_code < 300, back.json()
        spend(shop)

        data = ask(owner).json()
        total = {k: D(v) for k, v in data["total"].items() if v is not None}
        with tenant_context(shop.id):
            paid = Payment.objects.filter(status="verified").aggregate(n=Sum("amount"))["n"]
            back = Refund.objects.aggregate(n=Sum("amount"))["n"]
            tax = Bill.objects.get().tax
        assert (paid, back) == (D("588.17"), D("88.17"))
        assert (total["cash"], total["card"], total["refunds"]) == (D(300), D("288.17"), back)
        assert total["income"] == paid - back == D(500)
        # The tax in what was kept is the same share as on the bill.
        assert total["tax"] == (tax * 500 / D("588.17")).quantize(D("0.01")) == D("57.53")
        assert total["revenue"] == D("442.47")
        assert (total["purchases"], total["expenses"]) == (D(120), D(80))
        assert total["profit"] == D("242.47")
        assert (data["total"]["orders"], data["total"]["bills"]) == (1, 1)
        [day] = data["days"]
        assert (D(day["income"]), D(day["spending"])) == (total["income"], D(200))
        assert sum(D(dish["value"]) for dish in data["dishes"]) == D("520.50")
        assert sum(data["hours"]) == 1
        assert data["expenses"] == [{"category": "rent", "amount": "80.00"}]

    def test_everything_paid_back_leaves_nothing(self, shop, owner, cashier, table):
        rules(shop, tax_rate=13, service_charge_rate=10)
        bill = make_bill(cashier).json()
        pay(cashier, bill, bill["total"])
        with tenant_context(shop.id):
            payment = Payment.objects.get()
        back = cashier.do(
            f"payments/{payment.id}/refund/", {"amount": bill["total"], "reason": "x"}, **key()
        )
        assert back.status_code < 300, back.json()
        total = ask(owner).json()["total"]
        assert (total["income"], total["tax"], total["profit"]) == ("0.00", "0.00", "0.00")

    def test_pretend_money_and_unpaid_bills_are_not_income(self, shop, owner, cashier, table):
        bill = make_bill(cashier).json()
        with tenant_context(shop.id):
            row = Bill.objects.get()
            Payment.objects.create(
                restaurant=shop.restaurant,
                branch=shop.main,
                bill=row,
                method="online",
                amount=bill["total"],
                currency="NPR",
                status="verified",
                is_simulated=True,
                verified_at=timezone.now(),
            )
        total = ask(owner).json()["total"]
        assert (total["income"], total["online"], total["simulated"]) == ("0.00", "0.00", "520.50")

    def test_a_payment_after_midnight_belongs_to_the_evening_before(
        self, shop, owner, cashier, table
    ):
        bill = make_bill(cashier).json()
        pay(cashier, bill, bill["total"])
        day = today(shop) - timedelta(days=3)
        start, _ = shop.main.day_bounds(day)
        with tenant_context(shop.id):
            Payment.objects.update(verified_at=start + timedelta(hours=22))  # 02:00 at night.
        assert ask(owner).json()["total"]["income"] == "0.00"
        assert ask(owner, first=day, last=day).json()["days"][0]["income"] == "520.50"
        after = day + timedelta(days=1)
        assert ask(owner, first=after, last=after).json()["total"]["income"] == "0.00"

    @pytest.mark.parametrize("zone", ["Asia/Kathmandu", "America/New_York", "Pacific/Auckland"])
    def test_the_database_and_python_agree_on_the_day(self, shop, cashier, table, zone):
        """Also in the hours when the clocks change."""
        bill = make_bill(cashier).json()
        pay(cashier, bill, bill["total"])
        shop.main.timezone = zone
        dice = random.Random(zone)  # noqa: S311 - which moments to try, not a secret.
        around = [datetime(2026, 3, 8, tzinfo=UTC), datetime(2026, 11, 1, tzinfo=UTC)]
        moments = [
            moment + timedelta(minutes=dice.randrange(-2880, 2880))
            for moment in around
            for _ in range(60)
        ]
        with tenant_context(shop.id):
            payment = Payment.objects.filter(status="verified")
            for moment in moments:
                payment.update(verified_at=moment)
                [found] = finance.by_day(payment, finance.business_day("verified_at", shop.main))
                assert found == shop.main.business_day(moment), moment

    def test_the_days_before_are_compared(self, shop, owner):
        day = today(shop)
        spend(shop, goods="10.00", other="5.00", day=day)
        spend(shop, goods="20.00", other="5.00", day=day - timedelta(days=7))
        spend(shop, goods="99.00", other="9.00", day=day - timedelta(days=14))
        data = ask(owner, first=day - timedelta(days=6)).json()
        assert data["previous_first"] == str(day - timedelta(days=13))
        assert data["previous_last"] == str(day - timedelta(days=7))
        assert (data["total"]["spending"], data["previous"]["spending"]) == ("15.00", "25.00")
        assert len(data["days"]) == 7

    def test_branches_add_up_to_the_total(self, shop, owner):
        spend(shop)
        spend(shop, goods="50.00", other="1.50", branch=shop.second)
        data = ask(owner).json()
        rows = {row["name"]: D(row["figures"]["spending"]) for row in data["branches"]}
        assert rows == {"a main": D(200), "a second": D("51.50")}
        assert D(data["total"]["spending"]) == sum(rows.values())

    def test_pay_is_for_those_who_manage_salaries(self, shop, owner):
        with tenant_context(shop.id):
            SalaryPayment.objects.create(
                restaurant=shop.restaurant,
                member=shop.waiter_membership,
                amount=1000,
                period_start=today(shop),
                period_end=today(shop),
                paid_on=today(shop),
                recorded_by=Membership.objects.get(user=shop.owner),
            )
        total = ask(owner).json()["total"]
        assert (total["pay"], total["profit"]) == ("1000.00", "-1000.00")
        assert ask(owner, branch_id=shop.main.id).json()["total"]["pay"] is None
        role = make_role(shop, "Bookkeeper", [P.REPORT_FINANCE], tier="manager")
        bookkeeper = Actor(make_member(shop, "books", (role, None)).user, shop)
        total = ask(bookkeeper).json()["total"]
        assert (total["pay"], total["profit"]) == (None, "0.00")

    def test_only_the_branches_one_may_see(self, shop):
        spend(shop)
        spend(shop, goods="50.00", branch=shop.second)
        role = make_role(shop, "Reports", [P.REPORT_FINANCE], tier="manager")
        here = Actor(make_member(shop, "here", (role, shop.main)).user, shop)
        data = ask(here).json()
        assert [row["name"] for row in data["branches"]] == ["a main"]
        assert data["total"]["spending"] == "200.00"
        assert sum(D(row["amount"]) for row in data["expenses"]) == D(80)
        assert ask(here, branch_id=shop.second.id).status_code == 403
        assert ask(here, "staff").status_code == 403

    def test_another_restaurants_branch_and_money(self, shop, b, owner):
        spend(b, goods="777.00")
        assert ask(owner).json()["total"]["spending"] == "0.00"
        assert ask(owner, branch_id=b.main.id).status_code == 403

    @pytest.mark.parametrize(
        ("first", "last"),
        [("2026-02-02", "2026-02-01"), ("2024-01-01", "2026-01-01"), ("x", "2026-01-01")],
    )
    def test_periods_that_make_no_sense(self, owner, first, last):
        assert ask(owner, first=first, last=last).status_code == 400


class TestStaff:
    def test_what_everyone_did(self, shop, owner, cashier, table):
        bill = make_bill(cashier).json()
        pay(cashier, bill, bill["total"])
        waiter, now = shop.waiter_membership, timezone.now()
        here = {"restaurant": shop.restaurant, "branch": shop.main}
        start, _ = shop.main.day_bounds(today(shop) - timedelta(days=2))
        start += timedelta(hours=6)
        hour = timedelta(hours=1)
        with tenant_context(shop.id):
            TableSession.objects.update(waiter=waiter)
            for day, (came, left) in enumerate(
                [(timedelta(minutes=4), 8 * hour), (timedelta(minutes=30), None)]
            ):
                begins = start + timedelta(days=day)
                Shift.objects.create(
                    **here,
                    member=waiter,
                    starts_at=begins,
                    ends_at=begins + 8 * hour,
                    clocked_in_at=begins + came,
                    clocked_out_at=begins + left if left else None,
                )
            Shift.objects.create(  # Nobody came.
                **here, member=waiter, starts_at=start - 4 * hour, ends_at=start - 2 * hour
            )
            Shift.objects.create(  # Not over yet.
                **here, member=waiter, starts_at=now - hour, ends_at=now + hour
            )
            Task.objects.create(**here, title="Glasses", done_at=now, done_by=waiter)
        rows = ask(owner, "staff", first=today(shop) - timedelta(days=3)).json()["results"]
        people = {row["name"]: row for row in rows}
        row = people["waiter-a"]
        assert (row["shifts"], row["late"], row["missed"]) == (3, 1, 1)
        assert (row["planned"], row["worked"]) == ("18.0", "15.4")
        assert (row["parties"], row["served_value"], row["tasks_done"]) == (1, "520.50", 1)
        assert people["cashier"]["payments"] == 1
        assert "pay" not in row and "amount" not in row


class TestPlatform:
    def yesterday(self):
        return timezone.localdate() - timedelta(days=1)

    def test_counts_without_names_or_money(self, shop, b, table):
        day = self.yesterday()
        with tenant_context(shop.id):
            Order.objects.update(business_day=day)
        call_command("housekeeping", verbosity=0)
        row = PlatformDay.objects.get(day=day)
        assert (row.orders, row.restaurants) == (1, 1)
        browser = sign_in(make_staff("boss", "owner").user)
        data = browser.get(f"/platform/analytics/?first={day}&last={timezone.localdate()}").json()
        assert (data["first"], data["last"]) == (str(day), str(day))  # Today is not over.
        assert (data["total"]["orders"], data["active_restaurants"]) == (1, 2)
        text = str(data)
        assert "Restaurant a" not in text and str(shop.id) not in text

    def test_missed_days_are_made_up_for_and_nothing_counts_twice(self, shop, table):
        collect()
        collect()
        days = PlatformDay.objects.values_list("day", flat=True)
        assert len(days) == 35 and max(days) == self.yesterday()
        PlatformDay.objects.filter(day=date.today() - timedelta(days=9)).delete()
        collect()
        assert PlatformDay.objects.count() == 35

    def test_only_with_permission(self, shop):
        path = f"/platform/analytics/?first={self.yesterday()}&last={self.yesterday()}"
        granted = make_staff("admin", "admin", ["platform.analytics.view"]).user
        assert sign_in(granted).get(path).status_code == 200
        assert sign_in(make_staff("other", "admin").user).get(path).status_code == 403
        assert sign_in(shop.owner).get(path).status_code == 403
        assert Browser().get(path).status_code == 401
