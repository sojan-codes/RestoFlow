"""Reservations, reviews, complaints and loyalty points."""

import threading
from datetime import timedelta

import pytest
from django.core import mail
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.discovery.models import Listing
from apps.engagement.models import LoyaltyEntry, LoyaltyProgram, Reservation, Review
from apps.notifications.models import Notification
from apps.orders.models import Customer
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Restaurant

from .conftest import Browser, make_user, run_jobs, sign_in
from .test_billing import key, pay, rules
from .test_orders import ALWAYS, Guest, Staff, first, person, set_up
from .test_restaurant_access import P, code


@pytest.fixture
def shop(a):
    set_up(a)
    with tenant_context(a.id):
        Branch.objects.update(opening_hours=ALWAYS)
    return a


@pytest.fixture
def owner(shop):
    return Staff(shop.owner, shop)


@pytest.fixture
def asha(db):
    return make_user("asha")


def visit(shop, user, *, served=True, table=0):
    """A signed-in guest with two fried momo (460.00)."""
    guest = Guest(shop, table=table, browser=sign_in(user))
    guest.add(shop.momo, shop.fried, quantity=2)
    guest.order()
    if served:
        staff, order = Staff(shop.owner, shop), first(guest)["id"]
        staff.do(f"kitchen/orders/{order}/ready/")
        assert staff.do(f"orders/{order}/serve/").status_code == 200
    guest.session = Staff(shop.owner, shop).see("sessions/")[0]["id"]
    return guest


def notices(shop, user):
    with tenant_context(shop.id):
        return list(Notification.objects.filter(membership__user=user).values_list("type", flat=1))


# --- reservations --------------------------------------------------------------------------


def evening(days=2):
    moment = timezone.now() + timedelta(days=days)
    return moment.replace(hour=12, minute=0, second=0, microsecond=0)


def wish(shop, **changes):
    return {
        "branch_id": str(shop.main.id),
        "name": "Asha Rai",
        "phone": "+977 9800000000",
        "party_size": 4,
        "starts_at": evening().isoformat(),
    } | changes


class TestReservations:
    @pytest.fixture
    def browser(self, asha):
        return sign_in(asha)

    @pytest.fixture
    def path(self, shop):
        return f"/public/{shop.restaurant.slug}/reservations/"

    def test_full_path(self, shop, owner, browser, path):
        made = browser.post(path, wish(shop, note="By the window"))
        assert made.status_code == 201
        assert made.json()["status"] == "requested"
        assert notices(shop, shop.owner) == ["reservation.requested"]
        assert notices(shop, shop.waiter) == []  # May not manage reservations.

        [row] = owner.see("reservations/")
        step = f"reservations/{row['id']}/step/"
        data = {"status": "confirmed", "table_id": str(shop.tables[0].id), "answer": "Welcome!"}
        assert owner.do(step, data).json()["table"] == "1"
        run_jobs()
        assert mail.outbox[-1].to == ["asha@example.com"]
        assert "Welcome!" in mail.outbox[-1].body
        [place] = browser.get("/account/places/").json()["results"]
        assert place["reservations"][0]["status"] == "confirmed"
        assert owner.do(step, {"status": "seated"}).json()["status"] == "seated"
        assert code(owner.do(step, {"status": "cancelled"})) == "wrong_status"

    def test_needs_an_account(self, shop, path):
        assert Browser().post(path, wish(shop)).status_code in (401, 403)

    @pytest.mark.parametrize(
        "changes",
        [
            {"starts_at": (timezone.now() - timedelta(hours=1)).isoformat()},
            {"starts_at": (timezone.now() + timedelta(days=200)).isoformat()},
            {"party_size": 0},
            {"phone": "call me"},
        ],
    )
    def test_wishes_that_make_no_sense(self, shop, browser, path, changes):
        assert browser.post(path, wish(shop, **changes)).status_code == 400

    def test_requests_at_another_branch_are_announced(self, shop, b, owner, browser, path):
        def waiting(staff):
            answer = staff.get("reservations/waiting/").json()
            return {row["branch"]["name"]: row["count"] for row in answer["results"]}

        assert waiting(owner) == {}
        browser.post(path, wish(shop))
        there = wish(shop, branch_id=str(shop.second.id))
        made = [browser.post(path, there).json() for _ in range(2)]
        assert waiting(owner) == {shop.main.name: 1, shop.second.name: 2}
        assert waiting(person(shop, "desk", P.RESERVATION_MANAGE)) == {shop.main.name: 1}
        assert waiting(Staff(b.owner, b)) == {}
        at_second = Staff(shop.owner, shop, shop.second)
        for row in made:
            at_second.do(f"reservations/{row['id']}/step/", {"status": "declined"})
        assert waiting(owner) == {shop.main.name: 1}

    def test_not_while_closed(self, shop, browser, path):
        with tenant_context(shop.id):
            Branch.objects.update(opening_hours={})
        assert browser.post(path, wish(shop)).status_code == 400

    def test_only_five_at_a_time(self, shop, browser, path):
        answers = [browser.post(path, wish(shop)).status_code for _ in range(6)]
        assert answers == [201] * 5 + [409]

    def test_a_table_is_promised_once(self, shop, owner):
        call = {
            "name": "Bina",
            "phone": "9800000001",
            "party_size": 2,
            "starts_at": evening().isoformat(),
            "table_id": str(shop.tables[0].id),
        }
        assert owner.do("reservations/", call).json()["status"] == "confirmed"
        later = call | {"starts_at": (evening() + timedelta(hours=1)).isoformat()}
        assert code(owner.do("reservations/", later)) == "table_reserved"
        after = call | {"starts_at": (evening() + timedelta(hours=2)).isoformat()}
        assert owner.do("reservations/", after).status_code == 201
        elsewhere = call | {"table_id": str(shop.tables[2].id)}  # Of the second branch.
        assert owner.do("reservations/", elsewhere).status_code == 400

    def test_cancelling_ones_own_and_nobody_elses(self, shop, owner, browser, path):
        made = browser.post(path, wish(shop)).json()
        cancel = f"{path}{made['id']}/cancel/"
        assert sign_in(make_user("bina")).post(cancel).status_code == 404
        assert browser.post(cancel).status_code == 204
        assert notices(shop, shop.owner).count("reservation.cancelled") == 1
        run_jobs()
        assert mail.outbox == []  # They know already.

    def test_another_restaurants_staff(self, shop, b, browser, path):
        made = browser.post(path, wish(shop)).json()
        other = Staff(b.owner, b)
        step = f"reservations/{made['id']}/step/"
        assert other.do(step, {"status": "confirmed"}).status_code == 404


@pytest.mark.django_db(transaction=True)
def test_two_people_promise_the_same_table_at_once(a):
    set_up(a)
    start = threading.Barrier(2)
    answers = []
    data = {
        "name": "Bina",
        "phone": "9800000001",
        "party_size": 2,
        "starts_at": evening().isoformat(),
        "table_id": str(a.tables[0].id),
    }

    def book(staff):
        try:
            start.wait()
            answers.append(staff.do("reservations/", data).status_code)
        finally:
            connection.close()

    threads = [threading.Thread(target=book, args=(Staff(a.owner, a),)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers) == [201, 409]


# --- reviews and complaints ----------------------------------------------------------------


def everywhere(staff, path):
    """From the list of the whole restaurant, not of one branch."""
    answer = staff.get(path)
    return answer.json()["results"] if answer.status_code == 200 else answer


def own_place(guest):
    [place] = guest.browser.get("/account/places/").json()["results"]
    return place


def notice_of(shop, kind):
    with tenant_context(shop.id):
        return Notification.objects.filter(type=kind).first().data


class TestAllBranches:
    """An owner looks at one branch, and the guest was at another."""

    def test_owners_find_both_kinds_wherever_they_were_written(self, shop, owner, asha):
        guest = visit(shop, asha)
        guest.post(f"visits/{guest.session}/review/", {"rating": 3})
        guest.post(f"visits/{guest.session}/complaint/", {"body": "Cold soup"})
        there = Staff(shop.owner, shop, shop.second)
        there.do("complaints/", {"body": "At the second branch"})
        assert there.see("reviews/") == []  # The list of one branch hides it.
        assert len(everywhere(there, "reviews/")) == 1
        found = {row["branch"]["name"] for row in everywhere(there, "complaints/")}
        assert found == {shop.main.name, shop.second.name}

    def test_others_only_where_they_may(self, shop, b, owner):
        elsewhere = Staff(shop.owner, shop, shop.second)
        elsewhere.do("complaints/", {"body": "At the second branch"})
        owner.do("complaints/", {"body": "Here"})
        helper = person(shop, "helper", P.COMPLAINT_MANAGE)
        assert [row["body"] for row in everywhere(helper, "complaints/")] == ["Here"]
        assert everywhere(helper, "reviews/").status_code == 403
        assert everywhere(Staff(b.owner, b), "complaints/") == []
        assert Staff(b.owner, shop).get("complaints/").status_code == 404


class TestReviews:
    def test_full_path(self, shop, owner, asha):
        with tenant_context(shop.id):
            Restaurant.objects.filter(id=shop.id).update(is_listed=True)
        guest = visit(shop, asha)
        path = f"visits/{guest.session}/review/"
        assert guest.post(path, {"rating": 4, "comment": "Good momo"}).status_code == 200
        guest.post(path, {"rating": 5, "comment": "Great momo"})  # Changed, not added.
        [review] = Browser().get(f"{guest.base}/reviews/").json()["results"]
        assert (review["rating"], review["comment"], review["author"]) == (5, "Great momo", "asha")
        assert "asha@example.com" not in str(review)
        run_jobs()
        listing = Listing.objects.get(id=shop.main.id)
        assert (listing.rating, listing.review_count) == (5, 1)

        answer = owner.do(f"reviews/{review['id']}/answer/", {"reply": "Thank you!"}).json()
        assert answer["reply"] == "Thank you!"
        owner.do(f"reviews/{review['id']}/answer/", {"is_hidden": True})
        assert Browser().get(f"{guest.base}/reviews/").json()["results"] == []
        run_jobs()
        listing.refresh_from_db()
        assert listing.review_count == 1  # Hiding bad reviews does not improve the rating.

    def test_only_after_something_was_served(self, shop, asha):
        guest = visit(shop, asha, served=False)
        path = f"visits/{guest.session}/review/"
        assert guest.post(path, {"rating": 1}).status_code == 404

    def test_only_by_those_who_were_there(self, shop, asha):
        guest = visit(shop, asha)
        path = f"{guest.base}/visits/{guest.session}/review/"
        assert sign_in(make_user("bina")).post(path, {"rating": 1}).status_code == 404
        assert Browser().post(path, {"rating": 1}).status_code in (401, 403)

    def test_not_about_ones_own_workplace(self, shop, owner):
        guest = visit(shop, shop.owner)
        answer = guest.post(f"visits/{guest.session}/review/", {"rating": 5})
        assert code(answer) == "own_restaurant"
        with tenant_context(shop.id):
            assert not Review.objects.exists()

    def test_the_author_sees_the_answer_and_can_change_the_review(self, shop, owner, asha):
        guest = visit(shop, asha)
        path = f"visits/{guest.session}/review/"
        guest.post(path, {"rating": 2, "comment": "Slow"})
        [row] = everywhere(owner, "reviews/")
        owner.do(f"reviews/{row['id']}/answer/", {"reply": "Sorry!", "is_hidden": True})
        [own] = own_place(guest)["reviews"]
        assert (own["visit_id"], own["reply"], own["is_hidden"]) == (guest.session, "Sorry!", True)
        guest.post(path, {"rating": 4, "comment": "Better now"})
        [own] = own_place(guest)["reviews"]
        assert (own["rating"], own["comment"]) == (4, "Better now")
        # Writing it again does not undo what the restaurant decided.
        assert Browser().get(f"{guest.base}/reviews/").json()["results"] == []

    def test_the_notice_leads_to_the_review(self, shop, owner, asha):
        guest = visit(shop, asha)
        guest.post(f"visits/{guest.session}/review/", {"rating": 5})
        data = notice_of(shop, "review.new")
        [row] = everywhere(owner, f"reviews/?id={data['review_id']}")
        assert data["branch_id"] == row["branch"]["id"] == str(shop.main.id)
        assert everywhere(owner, f"reviews/?id={guest.session}") == []

    @pytest.mark.parametrize("rating", [0, 6, "good"])
    def test_one_to_five(self, shop, asha, rating):
        guest = visit(shop, asha)
        answer = guest.post(f"visits/{guest.session}/review/", {"rating": rating})
        assert answer.status_code == 400


class TestComplaints:
    def test_full_path(self, shop, owner, asha):
        guest = visit(shop, asha)
        sent = guest.post(f"visits/{guest.session}/complaint/", {"body": "Cold soup"})
        assert sent.status_code == 201
        [row] = owner.see("complaints/")
        assert (row["person"], row["contact"]) == ("asha", "asha@example.com")
        path = f"complaints/{row['id']}/"
        assert owner.change(path, {"status": "resolved"}).status_code == 400  # How?
        helper = str(shop.manager_membership.id)
        owner.change(path, {"status": "in_progress", "assigned_to_id": helper})
        done = {"status": "resolved", "resolution": "A free tea next time"}
        assert owner.change(path, done).json()["resolved_at"]
        [place] = guest.browser.get("/account/places/").json()["results"]
        assert place["complaints"][0]["resolution"] == "A free tea next time"

    def test_also_when_the_food_never_came(self, shop, owner, asha):
        guest = visit(shop, asha, served=False)
        sent = guest.post(f"visits/{guest.session}/complaint/", {"body": "An hour, and nothing"})
        assert sent.status_code == 201
        stranger = sign_in(make_user("bina"))
        path = f"{guest.base}/visits/{guest.session}/complaint/"
        assert stranger.post(path, {"body": "Me too"}).status_code == 404

    def test_staff_see_which_visit_it_is_about(self, shop, owner, asha):
        guest = visit(shop, asha)
        guest.post(f"visits/{guest.session}/complaint/", {"body": "Cold soup"})
        number = first(guest)["number"]
        data = notice_of(shop, "complaint.new")
        [row] = everywhere(owner, f"complaints/?id={data['complaint_id']}")
        assert row["visit"]["id"] == guest.session
        assert (row["visit"]["place"], row["visit"]["orders"]) == (shop.tables[0].label, [number])
        assert row["branch"] == {"id": str(shop.main.id), "name": shop.main.name}
        owner.do("complaints/", {"body": "By phone"})
        assert everywhere(owner, "complaints/")[0]["visit"] is None

    def test_the_guest_hears_of_every_answer_once(self, shop, owner, asha):
        guest = visit(shop, asha)
        guest.post(f"visits/{guest.session}/complaint/", {"body": "Cold soup"})
        [row] = everywhere(owner, "complaints/")
        path = f"complaints/{row['id']}/"
        owner.change(path, {"status": "in_progress"})
        run_jobs()
        assert mail.outbox == []  # Nothing to read yet, but the page says it.
        assert own_place(guest)["complaints"][0]["status"] == "in_progress"
        owner.change(path, {"status": "resolved", "resolution": "Tea is on us"})
        helper = str(shop.manager_membership.id)
        same = {"status": "resolved", "resolution": "Tea is on us", "assigned_to_id": helper}
        owner.change(path, same)
        run_jobs()
        [sent] = mail.outbox
        assert sent.to == ["asha@example.com"]
        assert "Tea is on us" in sent.body and "Cold soup" in sent.body

    def test_open_and_resolved_apart(self, shop, owner):
        for body in ("One", "Two"):
            owner.do("complaints/", {"body": body})
        newest = everywhere(owner, "complaints/")[0]
        done = {"status": "resolved", "resolution": "Done"}
        owner.change(f"complaints/{newest['id']}/", done)
        assert [c["body"] for c in everywhere(owner, "complaints/?resolved=false")] == ["One"]
        assert [c["body"] for c in everywhere(owner, "complaints/?resolved=true")] == ["Two"]

    def test_reviews_are_not_enough_to_see_complaints(self, shop, owner):
        owner.do("complaints/", {"name": "Bina", "body": "Too loud"})
        reader = person(shop, "reader", P.REVIEW_MANAGE)
        assert reader.see("complaints/").status_code == 403


# --- points --------------------------------------------------------------------------------


def program(shop, **changes):
    fields = {"is_active": True, "points_per_100": 100, "point_value": 1, "minimum_points": 50}
    with tenant_context(shop.id):
        LoyaltyProgram.objects.update_or_create(
            restaurant=shop.restaurant, defaults=fields | changes
        )


def give(shop, user, points):
    with tenant_context(shop.id):
        customer, _ = Customer.objects.get_or_create(restaurant=shop.restaurant, user=user)
        LoyaltyEntry.objects.create(
            restaurant=shop.restaurant, customer=customer, points=points, reason="adjusted"
        )


def points_of(browser):
    [place] = browser.get("/account/places/").json()["results"]
    return place["points"]


def give_money_back(staff, payment, amount):
    data = {"amount": amount, "reason": "Cold"}
    answer = staff.do(f"payments/{payment['id']}/refund/", data, **key())
    assert answer.status_code == 201, answer.json()


def bill_for(guest):
    return guest.post("bills/", {"scope": "all"}).json()["bills"][0]


class TestPoints:
    def test_paying_earns_once(self, shop, owner, asha):
        program(shop)
        guest = visit(shop, asha)
        bill = bill_for(guest)
        assert points_of(guest.browser) == 0
        pay(owner, bill, 200)
        assert points_of(guest.browser) == 0  # Not paid in full yet.
        pay(owner, bill, 260)
        assert points_of(guest.browser) == 460

    def test_each_for_their_own_dishes(self, shop, owner, asha):
        program(shop)
        guest = visit(shop, asha)
        friend = Guest(shop, "Bina")  # Without an account.
        friend.add(shop.tea)
        friend.order()
        pay(owner, bill_for(guest), "520.50")
        assert points_of(guest.browser) == 460

    def test_nothing_while_it_is_off(self, shop, owner, asha):
        guest = visit(shop, asha)
        bill = bill_for(guest)
        pay(owner, bill, 460)
        assert points_of(guest.browser) == 0
        assert code(guest.post(f"bills/{bill['id']}/points/", {"points": 50})) == "no_program"

    def test_pretend_money_earns_nothing(self, shop, asha):
        program(shop)
        rules(shop, demo_payments=True)
        guest = visit(shop, asha)
        bill = bill_for(guest)
        data = {"provider": "simulated"}
        started = guest.post(f"bills/{bill['id']}/payments/", data, **{"Idempotency-Key": "a" * 32})
        reference = started.json()["pay_url"].rsplit("/", 1)[1]
        Browser().post(f"/simulated-payments/{reference}/", {"outcome": "paid"})
        status = Browser().get(f"{guest.base}/payments/{started.json()['payment_id']}/")
        assert status.json()["status"] == "verified"
        assert points_of(guest.browser) == 0

    def test_spending(self, shop, owner, asha):
        program(shop)
        give(shop, asha, 100)
        guest = visit(shop, asha)
        bill = bill_for(guest)
        path = f"bills/{bill['id']}/points/"
        assert guest.post(path, {"points": 101}).status_code == 400
        assert guest.post(path, {"points": 49}).status_code == 400
        [after] = guest.post(path, {"points": 60}).json()["bills"]
        assert after["total"] == "400.00"
        assert points_of(guest.browser) == 40
        assert code(guest.post(path, {"points": 50})) in ("already_applied", "invalid")
        pay(owner, after, 400)
        assert points_of(guest.browser) == 440  # None for the part paid with points.

    def test_points_cover_at_most_the_bill(self, shop, owner, asha):
        program(shop)
        give(shop, asha, 1000)
        guest = visit(shop, asha)
        bill = bill_for(guest)
        [after] = guest.post(f"bills/{bill['id']}/points/", {"points": 1000}).json()["bills"]
        assert (after["total"], after["status"]) == ("0.00", "paid")
        assert points_of(guest.browser) == 540

    def test_a_cancelled_bill_gives_them_back(self, shop, owner, asha):
        program(shop)
        give(shop, asha, 100)
        guest = visit(shop, asha)
        bill = bill_for(guest)
        guest.post(f"bills/{bill['id']}/points/", {"points": 100})
        assert points_of(guest.browser) == 0
        assert owner.do(f"bills/{bill['id']}/void/", {"reason": "Wrong"}).status_code == 200
        assert points_of(guest.browser) == 100

    def test_a_refund_takes_earned_points_in_proportion(self, shop, owner, asha):
        program(shop)
        guest = visit(shop, asha)
        payment = pay(owner, bill_for(guest), 460).json()["payments"][0]
        assert points_of(guest.browser) == 460
        give_money_back(owner, payment, 115)
        assert points_of(guest.browser) == 345
        give_money_back(owner, payment, "0.50")  # 115.5 points in all. Half a point stays.
        assert points_of(guest.browser) == 345
        give_money_back(owner, payment, "344.50")
        assert points_of(guest.browser) == 0

    def test_a_refund_takes_only_from_this_bill(self, shop, owner, asha):
        program(shop)
        give(shop, asha, 30)
        guest = visit(shop, asha)
        payment = pay(owner, bill_for(guest), 460).json()["payments"][0]
        give_money_back(owner, payment, 460)
        assert points_of(guest.browser) == 30

    def test_a_full_refund_returns_spent_points(self, shop, owner, asha):
        program(shop)
        give(shop, asha, 100)
        guest = visit(shop, asha)
        bill = bill_for(guest)
        [bill] = guest.post(f"bills/{bill['id']}/points/", {"points": 60}).json()["bills"]
        payment = pay(owner, bill, 400).json()["payments"][0]
        assert points_of(guest.browser) == 440
        give_money_back(owner, payment, 100)
        assert points_of(guest.browser) == 340  # The 60 are still spent.
        give_money_back(owner, payment, 300)
        assert points_of(guest.browser) == 100

    def test_a_refund_never_leaves_a_debt(self, shop, owner, asha):
        program(shop)
        guest = visit(shop, asha)
        payment = pay(owner, bill_for(guest), 460).json()["payments"][0]
        give(shop, asha, -400)  # Used elsewhere meanwhile.
        give_money_back(owner, payment, 460)
        assert points_of(guest.browser) == 0

    def test_a_refund_before_the_rest_is_paid(self, shop, owner, asha):
        program(shop)
        guest = visit(shop, asha)
        bill = bill_for(guest)
        payment = pay(owner, bill, 230).json()["payments"][0]
        give_money_back(owner, payment, 230)
        assert points_of(guest.browser) == 0
        pay(owner, bill, 230)
        assert points_of(guest.browser) == 230

    def test_adjusting_by_hand(self, shop, owner, asha):
        give(shop, asha, 10)
        with tenant_context(shop.id):
            customer = Customer.objects.get(user=asha)
        path = f"loyalty/{customer.id}/adjust/"
        assert code(owner.post(path, {"points": -11, "note": "Mistake"})) == "not_enough"
        members = owner.post(path, {"points": 5, "note": "Birthday"}).json()["members"]
        assert members[0]["points"] == 15
        assert owner.post(path, {"points": 5}).status_code == 400  # Needs a reason.

    def test_history_cannot_be_rewritten(self, shop, asha):
        give(shop, asha, 10)
        with tenant_context(shop.id):
            for change in (
                lambda: LoyaltyEntry.objects.update(points=999),
                lambda: LoyaltyEntry.objects.all().delete(),
            ):
                with pytest.raises(DatabaseError), transaction.atomic():
                    change()


@pytest.mark.django_db(transaction=True)
def test_the_same_points_do_not_pay_twice(a):
    """One person at two tables uses all their points on both bills at the same moment."""
    set_up(a)
    program(a)
    user = make_user("asha")
    give(a, user, 100)
    guests = []
    for table in (0, 1):
        guest = visit(a, user, served=False, table=table)
        guest.bill = bill_for(guest)["id"]
        guests.append(guest)
    start = threading.Barrier(2)
    answers = []

    def use(guest):
        try:
            start.wait()
            answers.append(guest.post(f"bills/{guest.bill}/points/", {"points": 100}).status_code)
        finally:
            connection.close()

    threads = [threading.Thread(target=use, args=(guest,)) for guest in guests]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers) == [200, 400]
    assert points_of(guests[0].browser) == 0


@pytest.mark.django_db(transaction=True)
def test_two_refunds_at_once_take_all_points(a):
    """Each of them has to know about the other, or points for half of the money would stay."""
    set_up(a)
    program(a)
    guest = visit(a, make_user("asha"))
    bill, staff = bill_for(guest), Staff(a.owner, a)
    pay(staff, bill, 230)
    payments = pay(staff, bill, 230).json()["payments"]
    assert points_of(guest.browser) == 460
    start = threading.Barrier(2)

    def refund(browser, payment):
        try:
            start.wait()
            give_money_back(browser, payment, 230)
        finally:
            connection.close()

    threads = [threading.Thread(target=refund, args=(Staff(a.owner, a), p)) for p in payments]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert points_of(guest.browser) == 0


def test_nobody_sees_another_restaurants_rows(shop, b, asha):
    program(shop)
    give(shop, asha, 100)
    visit(shop, asha)
    sign_in(asha).post(f"/public/{shop.restaurant.slug}/reservations/", wish(shop))
    with tenant_context(b.id):
        for model in (Reservation, Review, LoyaltyEntry, LoyaltyProgram):
            assert not model.objects.exists()
