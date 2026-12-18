import re
import uuid
from datetime import timedelta

import pytest
from django.core import mail
from django.core.management import call_command
from django.utils import timezone
from django_tasks_db.models import DBTaskResult

from apps.access.models import Membership, OwnershipChange, Role
from apps.applications.models import RestaurantApplication
from apps.audit.models import AuditLog
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Restaurant

from .conftest import Browser, make_user, sign_in
from .test_ownership import mails, open_link, token_for
from .test_platform_staff import make_staff
from .test_restaurant_access import Actor, code

FORM = {
    "restaurant_name": "Himal Kitchen",
    "contact_name": "Asha Rai",
    "email": "asha@example.com",
    "phone": "+977 1 5550000",
    "city": "Kathmandu",
    "address": "Thamel",
    "message": "Two floors.\nOpen since 2019.",
}


def submit(**changes):
    return Browser().post("/applications/", FORM | changes)


def track(token):
    return Browser().post("/applications/status/", {"token": token})


def tracking_token(address="asha@example.com"):
    [(_, body)] = mails()[address]
    return re.search(r"http://localhost:5173/application#token=(\S+)", body)[1]


@pytest.fixture
def reviewer(db):
    return sign_in(make_staff("reviewer", "admin", ["platform.application.review"]).user)


@pytest.fixture
def pending(db):
    submit()
    assert track(tracking_token()).json()["status"] == "pending"
    return RestaurantApplication.objects.get()


def decide(browser, application, what, data=None):
    return browser.post(f"/platform/applications/{application.id}/{what}/", data)


class TestPublicForm:
    def test_waits_for_confirmation_before_anyone_reviews_it(self, reviewer):
        response = submit(email="Asha@Example.com")
        assert (response.status_code, response.content) == (202, b"")
        application = RestaurantApplication.objects.get()
        assert application.status == "unconfirmed"
        assert reviewer.get("/platform/applications/").json()["results"] == []
        assert reviewer.get(f"/platform/applications/{application.id}/").status_code == 404
        assert decide(reviewer, application, "approve").status_code == 404
        assert decide(reviewer, application, "reject", {"reason": "x"}).status_code == 404

        token = tracking_token()
        assert "Himal" not in mail.outbox[0].body  # Never repeats what a stranger typed.
        first, again = track(token), track(token)
        assert first.json() == again.json()
        assert first.json()["status"] == "pending"
        [listed] = reviewer.get("/platform/applications/?status=pending").json()["results"]
        assert listed["restaurant_name"] == "Himal Kitchen"
        assert not Restaurant.objects.exists()

    def test_answer_is_the_same_for_known_and_unknown_addresses(self, db):
        make_user("asha")
        answers = {
            (r.status_code, r.content) for r in (submit(), submit(email="nobody@example.com"))
        }
        assert answers == {(202, b"")}

    def test_applicants_cannot_set_the_outcome(self, db):
        submit(status="approved", reason="x", created_restaurant=str(uuid.uuid7()))
        application = RestaurantApplication.objects.get()
        assert (application.status, application.created_restaurant) == ("unconfirmed", None)

    @pytest.mark.parametrize(
        ("change", "field"),
        [
            ({"restaurant_name": ""}, "restaurant_name"),
            ({"restaurant_name": "Good\nDear customer, pay here"}, "restaurant_name"),
            ({"contact_name": "x" * 151}, "contact_name"),
            ({"email": "nonsense"}, "email"),
            ({"city": None}, "city"),
            ({"message": "x" * 1001}, "message"),
        ],
    )
    def test_invalid_input(self, db, change, field):
        assert list(submit(**change).json()["error"]["fields"]) == [field]
        assert not RestaurantApplication.objects.exists()

    def test_limits(self, db):
        assert [submit().status_code for _ in range(4)] == [202, 202, 202, 429]
        others = [submit(email=f"p{i}@example.com").status_code for i in range(3)]
        assert others == [202, 429, 429]  # The address has now sent five.

    def test_links(self, pending):
        for bad in ("junk", "", make_staff("x", "support").id.hex):
            assert track(bad).status_code == 400
        assert b"asha@example.com" not in track(tracking_token_of(pending)).content

    def test_unconfirmed_ones_are_deleted_after_a_week(self, pending):
        for email in ("old@example.com", "recent@example.com"):
            submit(email=email)
        old = timezone.now() - timedelta(days=8)
        RestaurantApplication.objects.exclude(email="recent@example.com").update(created_at=old)
        call_command("housekeeping", verbosity=0)
        left = set(RestaurantApplication.objects.values_list("email", flat=True))
        assert left == {"asha@example.com", "recent@example.com"}


def tracking_token_of(application):
    from apps.applications.services import make_tracking_token

    return make_tracking_token(application)


class TestApproval:
    def test_from_form_to_first_sign_in(self, a, reviewer, pending):
        result = decide(reviewer, pending, "approve").json()
        restaurant = Restaurant.objects.get(id=result["created_restaurant"])
        assert (restaurant.name, restaurant.slug) == ("Himal Kitchen", "himal-kitchen")
        with tenant_context(restaurant.id):
            assert Branch.objects.count() == 1
            assert Role.objects.count() == 6
            assert not Membership.objects.exists()

        # Nobody can enter yet. Least of all the person who approved it.
        path = f"/restaurants/{restaurant.id}/access/"
        assert reviewer.get(path).status_code == 404
        applicant = make_user("asha")
        assert sign_in(applicant).get(path).status_code == 404

        token = token_for(mails(), "asha@example.com", "accept")
        assert code(open_link(a.owner, "accept", token)) == "wrong_account"
        assert open_link(applicant, "accept", token).status_code == 200
        assert sign_in(applicant).get(path).json()["is_owner"]
        assert sign_in(applicant).get(f"/restaurants/{a.id}/access/").status_code == 404
        assert Actor(a.owner, a).get("access/").status_code == 200

        entry = AuditLog.objects.get(action="application.approved")
        assert entry.actor.email == "reviewer@example.com"
        assert (entry.target_id, entry.details) == (pending.id, {"restaurant": str(restaurant.id)})
        assert track(tracking_token_of(pending)).json()["status"] == "approved"

    def test_decided_only_once(self, reviewer, pending):
        assert decide(reviewer, pending, "approve").status_code == 200
        for what, data in [("approve", None), ("reject", {"reason": "x"})]:
            assert code(decide(reviewer, pending, what, data)) == "already_decided"
        assert Restaurant.objects.count() == 1

    def test_web_address(self, a, reviewer, pending):
        assert code(decide(reviewer, pending, "approve", {"slug": "restaurant-a"})) == "slug_taken"
        assert decide(reviewer, pending, "approve", {"slug": "no spaces"}).status_code == 400
        assert decide(reviewer, pending, "approve", {"slug": "Himal"}).status_code == 200
        assert Restaurant.objects.filter(slug="himal").exists()

    def test_names_that_repeat_or_use_another_script(self, db, reviewer):
        for i, name in enumerate(["Momo", "Momo", "हिमाल", "हिमाल"]):
            submit(restaurant_name=name, email=f"p{i}@example.com")
            application = RestaurantApplication.objects.latest("id")
            track(tracking_token_of(application))
            assert decide(reviewer, application, "approve").status_code == 200
        slugs = set(Restaurant.objects.values_list("slug", flat=True))
        assert slugs == {"momo", "momo-2", "restaurant", "restaurant-2"}

    def test_nobody_approves_their_own(self, pending):
        own = make_staff("asha", "admin", ["platform.application.review"])
        browser = sign_in(own.user)
        for what, data in [("approve", None), ("reject", {"reason": "x"})]:
            assert code(decide(browser, pending, what, data)) == "own_application"
        assert not Restaurant.objects.exists()

    def test_all_or_nothing(self, reviewer, pending, monkeypatch):
        def broken(*args, **kwargs):
            raise RuntimeError

        mails()
        monkeypatch.setattr("apps.applications.services.record", broken)
        reviewer.client.raise_request_exception = False
        assert decide(reviewer, pending, "approve").status_code == 500
        pending.refresh_from_db()
        assert pending.status == "pending"
        assert not Restaurant.objects.exists()
        assert not DBTaskResult.objects.filter(status="READY").exists()

    def test_invitation_can_be_sent_again(self, reviewer, pending):
        assert decide(reviewer, pending, "resend-invitation").status_code == 404
        restaurant_id = decide(reviewer, pending, "approve").json()["created_restaurant"]
        mails()
        with tenant_context(restaurant_id):
            OwnershipChange.objects.update(expires_at=timezone.now())
        assert decide(reviewer, pending, "resend-invitation").status_code == 202
        token = token_for(mails(), "asha@example.com", "accept")
        assert open_link(make_user("asha"), "accept", token).status_code == 200
        assert code(decide(reviewer, pending, "resend-invitation")) == "already_accepted"


class TestRejection:
    def test_the_applicant_learns_why(self, reviewer, pending):
        assert decide(reviewer, pending, "reject", {}).status_code == 400
        reason = {"reason": "We need your registration number."}
        assert decide(reviewer, pending, "reject", reason).json()["status"] == "rejected"
        [(_, body)] = mails()["asha@example.com"]
        assert reason["reason"] in body
        seen = track(tracking_token_of(pending)).json()
        assert (seen["status"], seen["reason"]) == ("rejected", reason["reason"])
        assert code(decide(reviewer, pending, "approve")) == "already_decided"
        assert not Restaurant.objects.exists()
        assert AuditLog.objects.get(action="application.rejected").details == reason


def test_owners_are_told_about_suspension(a):
    admin = sign_in(make_staff("admin", "admin", ["platform.restaurant.manage"]).user)
    path = f"/platform/restaurants/{a.id}"
    admin.post(f"{path}/suspend/", {"reason": "Unpaid fees"})
    found = mails()
    assert {k: [s for s, _ in v] for k, v in found.items()} == {
        a.owner.email: ["Your restaurant was suspended"]
    }
    admin.post(f"{path}/reinstate/")
    assert mails()[a.owner.email][0][0] == "Your restaurant is active again"
