"""Adding, transferring, removing and recovering owners, and every way to get it wrong."""

import re
from datetime import timedelta

import pytest
from django.core import mail
from django.db import IntegrityError, transaction
from django.utils import timezone
from django_tasks_db.models import DBTaskResult

from apps.access import ownership
from apps.access.models import Membership, OwnershipChange
from apps.access.services import create_restaurant
from apps.audit.models import AuditLog
from apps.platform_admin.models import PlatformStaff
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .conftest import Browser, make_user, run_jobs, sign_in, with_recent_password
from .test_platform_staff import ALL, make_staff
from .test_restaurant_access import Actor, P, code, make_member, make_role, override, snapshot

NAME = "Restaurant a"


class Owner(Actor):
    """Someone who has just confirmed their password."""

    def __init__(self, user, tenant):
        super().__init__(user, tenant)
        with_recent_password(self.browser)

    def invite(self, email, name=NAME):
        return self.post("owners/invite/", {"email": email, "confirm_name": name})

    def transfer(self, email, name=NAME):
        return self.post("owners/transfer/", {"email": email, "confirm_name": name})

    def remove(self, member, name=NAME):
        return self.post(f"owners/{member.id}/remove/", {"confirm_name": name})


def open_link(user, stage, token):
    browser = with_recent_password(sign_in(user))
    return browser.post(f"/auth/ownership/{stage}/", {"token": token})


def mails():
    """Send what is queued and return {address: [(subject, body)]} for it."""
    mail.outbox.clear()
    run_jobs()
    found = {}
    for message in mail.outbox:
        found.setdefault(message.to[0], []).append((message.subject, message.body))
    return found


def token_for(found, address, stage):
    for _, body in found[address]:
        if match := re.search(rf"http://localhost:5173/ownership/{stage}#token=(\S+)", body):
            return match[1]
    raise AssertionError(f"no {stage} link for {address}")


def owners_of(tenant):
    with tenant_context(tenant.id):
        return set(ownership.active_owners().values_list("user__email", flat=True))


def membership(tenant, user):
    with tenant_context(tenant.id):
        return Membership.objects.exclude(status="removed").get(user=user)


def add_owner(tenant, name):
    user = make_user(name)
    with tenant_context(tenant.id):
        Membership.objects.create(restaurant=tenant.restaurant, user=user, is_owner=True)
    return user


def platform_actions():
    return list(
        AuditLog.objects.filter(action__startswith="ownership.")
        .order_by("id")
        .values_list("action", flat=True)
    )


def restaurant_actions(tenant):
    with tenant_context(tenant.id):
        return platform_actions()


@pytest.fixture
def owner(a):
    return Owner(a.owner, a)


@pytest.fixture
def new(db):
    return make_user("new")


def ask_and_confirm(a, request, email="new@example.com"):
    """The first two steps. Returns the acceptance token from the new owner's email."""
    assert request(email).status_code == 202
    token = token_for(mails(), a.owner.email, "confirm")
    assert open_link(a.owner, "confirm", token).status_code == 200
    return token_for(mails(), email, "accept")


class TestAddingAnOwner:
    def test_full_path(self, a, b, owner, new):
        other = snapshot(b)
        assert owner.invite("New@Example.com").json()["status"] == "unconfirmed"
        found = mails()
        assert set(found) == {a.owner.email}  # Nobody else hears of it before it is confirmed.
        assert owners_of(a) == {a.owner.email}

        assert (
            open_link(a.owner, "confirm", token_for(found, a.owner.email, "confirm")).json()[
                "status"
            ]
            == "waiting"
        )
        found = mails()
        assert [s for s, _ in found[a.owner.email]] == ["Someone was invited as an owner"]
        assert owners_of(a) == {a.owner.email}

        accepted = open_link(new, "accept", token_for(found, "new@example.com", "accept"))
        assert accepted.json()["slug"] == "restaurant-a"
        assert owners_of(a) == {a.owner.email, "new@example.com"}
        assert {s for m in mails().values() for s, _ in m} == {"There is a new owner"}

        # Full control here, and nothing anywhere else.
        assert Actor(new, a).get("owners/").status_code == 200
        assert Actor(new, b).get("access/").status_code == 404
        assert [r["id"] for r in sign_in(new).get("/auth/me/").json()["restaurants"]] == [str(a.id)]
        assert snapshot(b) == other

        done = ["ownership.requested", "ownership.confirmed", "ownership.added"]
        assert restaurant_actions(a) == done
        assert platform_actions() == ["ownership.added"]
        assert AuditLog.objects.get(action="ownership.added").target_id == a.id
        with tenant_context(a.id):
            change = OwnershipChange.objects.get()
        assert (change.status, change.email) == ("completed", "")

    def test_a_manager_who_becomes_owner_leaves_old_roles_behind(self, a, owner):
        override(a, a.manager_membership, "bill.view", "deny")
        token = ask_and_confirm(a, owner.invite, a.manager.email)
        assert open_link(a.manager, "accept", token).status_code == 200
        member = membership(a, a.manager)
        assert (member.id, member.is_owner) == (a.manager_membership.id, True)
        with tenant_context(a.id):
            assert not member.branch_assignments.exists()
            assert not member.overrides.exists()

    def test_needs_the_restaurants_name(self, owner):
        response = owner.invite("new@example.com", name="Restaurant b")
        assert list(response.json()["error"]["fields"]) == ["confirm_name"]

    def test_not_twice(self, a, owner):
        assert code(owner.invite(a.owner.email)) == "already_owner"
        assert owner.invite("new@example.com").status_code == 202
        assert code(owner.invite("new@example.com")) == "already_requested"
        assert code(owner.transfer("new@example.com")) == "already_requested"

    def test_daily_limit(self, owner):
        codes = [owner.invite(f"p{i}@example.com").status_code for i in range(11)]
        assert codes == [202] * 10 + [429]


class TestTransfer:
    def test_full_path(self, a, b, owner, new):
        token = ask_and_confirm(a, owner.transfer)
        assert owners_of(a) == {a.owner.email}  # Still the owner until the other accepts.
        assert open_link(new, "accept", token).status_code == 200
        assert owners_of(a) == {"new@example.com"}
        assert owner.get("access/").status_code == 404
        assert Actor(new, b).get("access/").status_code == 404
        assert set(mails()) == {a.owner.email, "new@example.com"}  # The former owner is told.
        for actions in (restaurant_actions(a)[-1:], platform_actions()):
            assert actions == ["ownership.transferred"]
        details = AuditLog.objects.get(action="ownership.transferred").details
        assert details == {"kind": "transfer", "previous_owners": [str(a.owner.id)]}

    def test_only_the_person_transferring_stops_being_owner(self, a, owner, new):
        add_owner(a, "partner")
        token = ask_and_confirm(a, owner.transfer)
        open_link(new, "accept", token)
        assert owners_of(a) == {"partner@example.com", "new@example.com"}

    def test_what_the_former_owner_started_ends_too(self, a, owner, new):
        friend = make_user("friend")
        pending = ask_and_confirm(a, owner.invite, "friend@example.com")
        token = ask_and_confirm(a, owner.transfer)
        open_link(new, "accept", token)
        assert Actor(new, a).get("owners/").json()["changes"] == []
        with tenant_context(a.id):
            assert not OwnershipChange.objects.exclude(email="").exists()
        assert code(open_link(friend, "accept", pending)) == "invalid_link"
        assert owners_of(a) == {"new@example.com"}


class TestRemoval:
    def confirm_removal(self, a, requester, target):
        assert Owner(requester, a).remove(membership(a, target)).status_code == 202
        return token_for(mails(), requester.email, "confirm")

    def test_the_last_owner_stays(self, a, owner):
        assert code(owner.remove(membership(a, a.owner))) == "last_owner"
        # A second owner who can no longer sign in does not count.
        partner = add_owner(a, "partner")
        partner.is_active = False
        partner.save()
        assert code(owner.remove(membership(a, a.owner))) == "last_owner"

    def test_remove_another_or_step_down(self, a, owner):
        partner, third = add_owner(a, "partner"), add_owner(a, "third")
        token = self.confirm_removal(a, a.owner, partner)
        assert partner.email in owners_of(a)
        assert open_link(a.owner, "confirm", token).status_code == 200
        assert owners_of(a) == {a.owner.email, third.email}
        assert Actor(partner, a).get("access/").status_code == 404
        assert partner.email in mails()

        token = self.confirm_removal(a, a.owner, a.owner)
        assert open_link(a.owner, "confirm", token).status_code == 200
        assert owners_of(a) == {third.email}
        assert platform_actions() == ["ownership.removed"] * 2

    def test_two_owners_cannot_remove_each_other(self, a):
        partner = add_owner(a, "partner")
        first = self.confirm_removal(a, a.owner, partner)
        second = self.confirm_removal(a, partner, a.owner)
        assert open_link(a.owner, "confirm", first).status_code == 200
        assert code(open_link(partner, "confirm", second)) == "invalid_link"
        assert owners_of(a) == {a.owner.email}

    def test_last_owner_rule_is_checked_again_at_the_end(self, a):
        partner = add_owner(a, "partner")
        token = self.confirm_removal(a, a.owner, a.owner)
        partner.is_active = False
        partner.save()
        assert code(open_link(a.owner, "confirm", token)) == "last_owner"
        assert owners_of(a) == {a.owner.email}


class TestLinksCannotBeMisused:
    def test_wrong_people(self, a, owner, new):
        partner, thief = add_owner(a, "partner"), make_user("thief")
        owner.invite("new@example.com")
        confirm = token_for(mails(), a.owner.email, "confirm")
        for person in (partner, new, thief, a.manager):  # Even another owner.
            assert code(open_link(person, "confirm", confirm)) == "wrong_account"
        open_link(a.owner, "confirm", confirm)
        accept = token_for(mails(), "new@example.com", "accept")
        for person in (thief, a.owner, a.manager):
            assert code(open_link(person, "accept", accept)) == "wrong_account"
        assert Browser().post("/auth/ownership/accept/", {"token": accept}).status_code == 401
        assert owners_of(a) == {a.owner.email, partner.email}

    def test_links_work_once_and_only_for_their_stage(self, a, owner, new):
        owner.invite("new@example.com")
        confirm = token_for(mails(), a.owner.email, "confirm")
        assert code(open_link(new, "accept", confirm)) == "invalid_link"
        open_link(a.owner, "confirm", confirm)
        assert code(open_link(a.owner, "confirm", confirm)) == "invalid_link"
        accept = token_for(mails(), "new@example.com", "accept")
        assert code(open_link(new, "confirm", accept)) == "invalid_link"
        assert open_link(new, "accept", accept).status_code == 200
        assert code(open_link(new, "accept", accept)) == "invalid_link"
        assert code(open_link(new, "accept", accept[:-2] + "xx")) == "invalid_link"

    @pytest.mark.parametrize("stage", ["confirm", "accept"])
    @pytest.mark.parametrize("reason", ["expired", "cancelled", "suspended", "requester_left"])
    def test_links_stop_working(self, a, owner, new, stage, reason):
        partner = add_owner(a, "partner")
        owner.invite("new@example.com")
        person, token = a.owner, token_for(mails(), a.owner.email, "confirm")
        if stage == "accept":
            open_link(a.owner, "confirm", token)
            person, token = new, token_for(mails(), "new@example.com", "accept")
        with tenant_context(a.id):
            change = OwnershipChange.objects.get()
            if reason == "expired":
                OwnershipChange.objects.update(expires_at=timezone.now())
            elif reason == "suspended":
                Restaurant.objects.filter(id=a.id).update(status="suspended")
            elif reason == "requester_left":
                Membership.objects.filter(user=a.owner).update(status="removed", is_owner=False)
        if reason == "cancelled":
            assert Actor(partner, a).post(f"owners/changes/{change.id}/cancel/").status_code == 204
        before = owners_of(a)
        assert code(open_link(person, stage, token)) == "invalid_link"
        assert owners_of(a) == before

    def test_jobs_hold_only_ids(self, a, owner):
        owner.invite("new@example.com")
        token = token_for(mails(), a.owner.email, "confirm")
        for job in DBTaskResult.objects.all():
            assert "@" not in str(job.args_kwargs)
            assert token not in str(job.args_kwargs)


class TestWhoMayTouchOwnership:
    def attempts(self, user, a):
        actor, target = Owner(user, a), membership(a, a.owner)
        return [
            actor.get("owners/"),
            actor.invite(user.email),
            actor.transfer(user.email),
            actor.remove(target),
            actor.post(f"owners/changes/{target.id}/cancel/"),
        ]

    def test_managers_and_employees_never(self, a):
        strongest = make_member(a, "strong", (make_role(a, "Max", P, "manager", P), None))
        for permission in ("ownership.manage", "data.export"):
            override(a, strongest, permission, "allow", by_owner=True)
        before = snapshot(a)
        for user in (a.waiter, a.manager, a.head_manager, strongest.user):
            assert {r.status_code for r in self.attempts(user, a)} == {403}
        assert snapshot(a) == before

    def test_outsiders_and_platform_staff_never(self, a, b):
        before = snapshot(a)
        for user in (b.owner, make_staff("boss", "owner").user, make_staff("x", "admin", ALL).user):
            assert {r.status_code for r in self.attempts(user, a)} == {404}
        assert snapshot(a) == before

    def test_changes_of_another_restaurant_do_not_exist(self, a, b, owner):
        other = Owner(b.owner, b)
        row = other.invite("new@example.com", name="Restaurant b").json()
        assert owner.post(f"owners/changes/{row['id']}/cancel/").status_code == 404
        assert owner.remove(membership(b, b.owner)).status_code == 404
        assert owner.get("owners/").json()["changes"] == []
        assert len(other.get("owners/").json()["changes"]) == 1


class TestRecovery:
    @pytest.fixture
    def boss(self, db):
        return with_recent_password(sign_in(make_staff("boss", "owner").user))

    def start(self, boss, a, **changes):
        data = {
            "email": "new@example.com",
            "confirm_name": NAME,
            "methods": ["government_id", "video_call"],
            "case": "CASE-17",
            "replaces_owners": True,
        } | changes
        return boss.post(f"/platform/restaurants/{a.id}/recoveries/", data)

    def end_waiting(self, a):
        with tenant_context(a.id):
            OwnershipChange.objects.filter(kind="recovery").update(not_before=timezone.now())

    def test_full_path(self, a, b, boss, new):
        make_staff("second-boss", "owner")
        other = snapshot(b)
        row = self.start(boss, a)
        assert row.status_code == 201
        found = mails()
        # Everyone who could object hears of it at once.
        assert set(found) == {
            a.owner.email,
            "new@example.com",
            "boss@example.com",
            "second-boss@example.com",
        }
        token = token_for(found, "new@example.com", "accept")
        early = open_link(new, "accept", token)
        assert (early.status_code, code(early)) == (409, "too_early")
        assert owners_of(a) == {a.owner.email}

        with tenant_context(a.id):
            wait = OwnershipChange.objects.get().not_before - timezone.now()
        assert timedelta(days=6, hours=23) < wait <= timedelta(days=7)
        self.end_waiting(a)
        assert open_link(new, "accept", token).status_code == 200
        assert owners_of(a) == {"new@example.com"}
        assert Actor(a.owner, a).get("access/").status_code == 404
        assert snapshot(b) == other

        started = AuditLog.objects.get(action="ownership.recovery_started")
        assert started.actor.email == "boss@example.com"
        assert started.details == {
            "case": "CASE-17",
            "methods": ["government_id", "video_call"],
            "replaces_owners": True,
        }
        with tenant_context(a.id):
            copy = AuditLog.objects.get(action="ownership.recovery_started")
            assert (copy.actor_id, copy.ip) == (None, None)
        assert platform_actions()[-1] == "ownership.transferred"

    def test_current_owners_can_stay(self, a, boss, new):
        self.start(boss, a, replaces_owners=False)
        token = token_for(mails(), "new@example.com", "accept")
        self.end_waiting(a)
        open_link(new, "accept", token)
        assert owners_of(a) == {a.owner.email, "new@example.com"}

    def test_an_owner_can_stop_it(self, a, boss, new):
        row = self.start(boss, a).json()
        token = token_for(mails(), "new@example.com", "accept")
        real_owner = Actor(a.owner, a)  # Needs no password, so nothing slows them down.
        assert [c["kind"] for c in real_owner.get("owners/").json()["changes"]] == ["recovery"]
        assert real_owner.post(f"owners/changes/{row['id']}/cancel/").status_code == 204
        self.end_waiting(a)
        assert code(open_link(new, "accept", token)) == "invalid_link"
        assert owners_of(a) == {a.owner.email}
        [listed] = boss.get(f"/platform/restaurants/{a.id}/recoveries/").json()["results"]
        assert (listed["status"], listed["email"]) == ("cancelled", "")

    def test_the_platform_can_stop_it(self, a, boss, new):
        row = self.start(boss, a).json()
        token = token_for(mails(), "new@example.com", "accept")
        path = f"/platform/restaurants/{a.id}/recoveries/{row['id']}/cancel/"
        assert boss.post(path).status_code == 204
        assert boss.post(path).status_code == 404
        self.end_waiting(a)
        assert code(open_link(new, "accept", token)) == "invalid_link"
        assert platform_actions()[-1] == "ownership.recovery_cancelled"

    def test_never_for_platform_staff(self, a, boss, new):
        make_staff("helper", "support")
        before = snapshot(a)
        for email in ("boss@example.com", "helper@example.com"):
            assert self.start(boss, a, email=email).status_code == 403
        # Nor for someone appointed while it was waiting.
        self.start(boss, a)
        token = token_for(mails(), "new@example.com", "accept")
        self.end_waiting(a)
        PlatformStaff.objects.create(user=new, role="admin")
        assert open_link(new, "accept", token).status_code == 403
        assert snapshot(a) == before

    @pytest.mark.parametrize(
        ("changes", "expected"),
        [
            ({"confirm_name": "Restaurant b"}, "wrong_name"),
            ({"email": "nobody@example.com"}, "no_account"),
            ({"email": "owner-a@example.com"}, "already_owner"),
            ({"methods": ["video_call"]}, "invalid"),
            ({"methods": ["video_call", "video_call"]}, "invalid"),
            ({"methods": ["trust me", "really"]}, "invalid"),
            ({"case": ""}, "invalid"),
            ({"case": "born 1990, lives at <...>"}, "invalid"),
            ({"replaces_owners": None}, "invalid"),
        ],
    )
    def test_everything_must_be_in_order(self, a, boss, new, changes, expected):
        assert code(self.start(boss, a, **changes)) == expected
        with tenant_context(a.id):
            assert not OwnershipChange.objects.exists()

    def test_one_at_a_time_and_not_while_suspended(self, a, boss, new):
        make_user("other")
        assert self.start(boss, a).status_code == 201
        assert code(self.start(boss, a, email="other@example.com")) == "already_requested"
        with tenant_context(a.id):
            OwnershipChange.objects.update(status="cancelled")
            Restaurant.objects.filter(id=a.id).update(status="suspended")
        assert code(self.start(boss, a)) == "restaurant_suspended"

    def test_ends_every_other_open_change(self, a, boss, new):
        friend = make_user("friend")
        pending = ask_and_confirm(a, Owner(a.owner, a).invite, "friend@example.com")
        self.start(boss, a, replaces_owners=False)
        token = token_for(mails(), "new@example.com", "accept")
        self.end_waiting(a)
        open_link(new, "accept", token)
        assert code(open_link(friend, "accept", pending)) == "invalid_link"

    def test_a_cancelled_recovery_leaves_the_first_invitation_usable(self, boss, new):
        """The restaurant has no owner yet, so without its invitation nobody could enter it."""
        restaurant = create_restaurant(name=NAME, slug="no-owner-yet")
        ownership.invite_first_owner(restaurant=restaurant, email="first@example.com")
        with tenant_context(restaurant.id):
            OwnershipChange.objects.update(expires_at=timezone.now())
        started = self.start(boss, restaurant)
        assert started.status_code == 201
        path = f"/platform/restaurants/{restaurant.id}/recoveries/{started.json()['id']}/cancel/"
        assert boss.post(path).status_code == 204
        mails()
        ownership.resend_first_invitation(restaurant.id)
        token = token_for(mails(), "first@example.com", "accept")
        assert open_link(make_user("first"), "accept", token).status_code == 200

    def test_the_database_insists_on_a_waiting_time(self, a):
        with (
            tenant_context(a.id),
            pytest.raises(IntegrityError, match="must_wait"),
            transaction.atomic(),
        ):
            OwnershipChange.objects.create(
                restaurant=a.restaurant,
                kind="recovery",
                status="waiting",
                email="x@example.com",
                expires_at=timezone.now(),
            )


def test_change_without_audit_record_is_undone(a, owner, new, monkeypatch):
    token = ask_and_confirm(a, owner.transfer)
    before = snapshot(a)
    calls = []

    def fails_on_the_platform_copy(action, **kwargs):
        calls.append(action)
        if len(calls) == 2:
            raise RuntimeError

    monkeypatch.setattr("apps.access.ownership.record", fails_on_the_platform_copy)
    browser = with_recent_password(sign_in(new))
    browser.client.raise_request_exception = False
    assert browser.post("/auth/ownership/accept/", {"token": token}).status_code == 500
    assert snapshot(a) == before
