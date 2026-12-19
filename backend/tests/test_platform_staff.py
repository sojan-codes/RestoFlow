import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction

from apps.accounts.models import User
from apps.audit.log import Action, record
from apps.audit.models import AuditLog
from apps.core.errors import Conflict
from apps.platform_admin.management.commands import create_platform_owner as command
from apps.platform_admin.models import PlatformSettings, PlatformStaff, PlatformStaffPermission
from apps.platform_admin.permissions import ASSIGNABLE, PlatformPermission
from apps.platform_admin.services import create_owner
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .conftest import PASSWORD, Browser, make_user, sign_in, with_recent_password

ALL = sorted(PlatformPermission)
ADMIN_MAX = sorted(ASSIGNABLE["admin"])
SUPPORT_MAX = sorted(ASSIGNABLE["support"])


def make_staff(name, role, permissions=()):
    user = make_user(name)
    staff = PlatformStaff.objects.create(user=user, role=role)
    for permission in permissions:
        PlatformStaffPermission.objects.create(staff=staff, permission=permission)
    return staff


@pytest.fixture
def owner(db):
    return make_staff("owner", "owner")


@pytest.fixture
def as_owner(owner):
    return sign_in(owner.user)


def platform_requests(restaurant_id, staff_id):
    """Every platform endpoint, with the permission it needs and a way to call it."""
    role = {"role": "support", "permissions": []}
    review = f"/platform/applications/{uuid.uuid7()}"
    recoveries = f"/platform/restaurants/{restaurant_id}/recoveries"
    ticket = f"/platform/support/{restaurant_id}/{uuid.uuid7()}"
    return [
        ("platform.staff.manage", lambda b: b.get("/platform/staff/")),
        (
            "platform.staff.manage",
            lambda b: b.post("/platform/staff/", {"email": "x@example.com", **role}),
        ),
        ("platform.staff.manage", lambda b: b.put(f"/platform/staff/{staff_id}/", role)),
        ("platform.staff.manage", lambda b: b.post(f"/platform/staff/{staff_id}/remove/")),
        ("platform.restaurant.view", lambda b: b.get("/platform/restaurants/")),
        ("platform.restaurant.view", lambda b: b.get(f"/platform/restaurants/{restaurant_id}/")),
        ("platform.audit.view", lambda b: b.get("/platform/audit-log/")),
        ("platform.settings.manage", lambda b: b.get("/platform/settings/")),
        ("platform.application.review", lambda b: b.get("/platform/applications/")),
        ("platform.application.review", lambda b: b.get(f"{review}/")),
        ("platform.application.review", lambda b: b.post(f"{review}/approve/")),
        ("platform.application.review", lambda b: b.post(f"{review}/reject/", {"reason": "x"})),
        ("platform.application.review", lambda b: b.post(f"{review}/resend-invitation/")),
        ("platform.ownership.recover", lambda b: b.get(f"{recoveries}/")),
        ("platform.ownership.recover", lambda b: b.post(f"{recoveries}/")),
        ("platform.ownership.recover", lambda b: b.post(f"{recoveries}/{staff_id}/cancel/")),
        ("platform.settings.manage", lambda b: b.put("/platform/settings/", {})),
        ("platform.support.handle", lambda b: b.get("/platform/support/")),
        ("platform.support.handle", lambda b: b.post("/platform/support/", {})),
        ("platform.support.handle", lambda b: b.get(f"{ticket}/")),
        ("platform.support.handle", lambda b: b.post(f"{ticket}/reply/", {"body": "x"})),
        ("platform.support.handle", lambda b: b.post(f"{ticket}/close/")),
        ("platform.support.handle", lambda b: b.post(f"{ticket}/access/", {})),
        ("platform.support.handle", lambda b: b.post(f"{ticket}/access/{staff_id}/end/")),
        ("platform.support.issue", lambda b: b.post(f"{ticket}/access/issue/", {})),
        (
            "platform.restaurant.manage",
            lambda b: b.post(f"/platform/restaurants/{restaurant_id}/suspend/", {"reason": "x"}),
        ),
        (
            "platform.restaurant.manage",
            lambda b: b.post(f"/platform/restaurants/{restaurant_id}/reinstate/"),
        ),
    ]


class TestWhoMayDoWhat:
    @pytest.mark.parametrize(
        ("role", "granted"),
        [
            ("owner", []),
            ("admin", []),
            ("admin", ["platform.restaurant.view"]),
            ("admin", ["platform.audit.view", "platform.restaurant.manage"]),
            ("admin", ALL),  # Even if too much was stored by mistake.
            ("support", []),
            ("support", ["platform.restaurant.view"]),
            ("support", ALL),
        ],
    )
    def test_each_endpoint_needs_exactly_its_permission(self, a, role, granted):
        effective = set(ALL if role == "owner" else ASSIGNABLE[role] & set(granted))
        person = make_staff("person", role, granted)
        target = make_staff("target", "support")
        browser = sign_in(person.user)
        with_recent_password(browser)
        assert browser.get("/auth/me/").json()["platform"] == {
            "role": role,
            "permissions": sorted(effective),
        }
        for permission, call in platform_requests(a.id, target.id):
            refused = call(browser).status_code == 403
            assert refused == (permission not in effective), permission

    def test_everyone_else_is_refused_everywhere(self, a, owner):
        for browser, code in [
            (Browser(), 401),
            (sign_in(make_user("nobody")), 403),
            (sign_in(a.owner), 403),  # Owning a restaurant means nothing here.
        ]:
            codes = {c(browser).status_code for _, c in platform_requests(a.id, owner.id)}
            assert codes == {code}
        assert sign_in(a.owner).get("/auth/me/").json()["platform"] is None

    def test_removal_applies_to_the_next_request(self, as_owner):
        staff = make_staff("admin", "admin", ["platform.restaurant.view"])
        browser = sign_in(staff.user)
        assert browser.get("/platform/restaurants/").status_code == 200
        assert as_owner.post(f"/platform/staff/{staff.id}/remove/").status_code == 204
        assert browser.get("/platform/restaurants/").status_code == 403
        assert browser.get("/auth/me/").json()["platform"] is None


class TestNoAccessInsideRestaurants:
    @pytest.mark.parametrize(
        ("role", "permissions"), [("owner", []), ("admin", ADMIN_MAX), ("support", SUPPORT_MAX)]
    )
    def test_restaurant_endpoints_treat_staff_as_strangers(self, a, role, permissions):
        browser = sign_in(make_staff("person", role, permissions).user)
        for path in ("", "branches/", f"branches/{a.main.id}/"):
            assert browser.get(f"/restaurants/{a.id}/{path}").status_code == 404
        assert browser.get("/auth/me/").json()["restaurants"] == []

    def test_restaurant_pages_show_account_details_only(self, a, as_owner):
        fields = {"id", "name", "slug", "status", "plan_id", "plan", "created_at"}
        [listed] = as_owner.get("/platform/restaurants/").json()["results"]
        detail = as_owner.get(f"/platform/restaurants/{a.id}/").json()
        assert set(listed) == set(detail) == fields
        assert as_owner.get(f"/platform/restaurants/{uuid.uuid7()}/").status_code == 404

    def test_audit_page_hides_events_inside_restaurants(self, a, as_owner):
        with tenant_context(a.id):
            record(Action.ACCESS_DENIED, actor=a.waiter, restaurant_id=a.id)
        record(Action.LOGIN, actor=a.waiter)
        for query in ("", f"?actor_id={a.waiter.id}", "?action=access.denied"):
            results = as_owner.get(f"/platform/audit-log/{query}").json()["results"]
            assert "access.denied" not in [x["action"] for x in results]


class TestManagingStaff:
    def test_appoint_change_and_remove(self, as_owner, owner):
        person = make_user("person")
        created = as_owner.post(
            "/platform/staff/",
            {"email": "Person@Example.com", "role": "support", "permissions": SUPPORT_MAX},
        )
        assert created.status_code == 201
        staff = created.json()
        assert (staff["role"], staff["permissions"]) == ("support", SUPPORT_MAX)

        changed = as_owner.put(
            f"/platform/staff/{staff['id']}/",
            {"role": "admin", "permissions": ["platform.audit.view"]},
        )
        assert changed.json()["permissions"] == ["platform.audit.view"]
        assert as_owner.post(f"/platform/staff/{staff['id']}/remove/").status_code == 204
        assert as_owner.post(f"/platform/staff/{staff['id']}/remove/").status_code == 404

        # Coming back starts from nothing but what is named now.
        again = as_owner.post(
            "/platform/staff/", {"email": person.email, "role": "admin", "permissions": []}
        ).json()
        assert (again["id"], again["permissions"], again["is_active"]) == (staff["id"], [], True)

        entries = AuditLog.objects.filter(action__startswith="platform.").order_by("id")
        assert [(e.action, e.details) for e in entries] == [
            ("platform.staff_appointed", {"role": "support", "permissions": SUPPORT_MAX}),
            (
                "platform.staff_changed",
                {
                    "role_before": "support",
                    "role_after": "admin",
                    "permissions_before": SUPPORT_MAX,
                    "permissions_after": ["platform.audit.view"],
                },
            ),
            ("platform.staff_removed", {"role": "admin", "permissions": ["platform.audit.view"]}),
            ("platform.staff_appointed", {"role": "admin", "permissions": []}),
        ]
        assert {(e.actor_id, e.target_id) for e in entries} == {(owner.user_id, person.id)}

    @pytest.mark.parametrize(
        ("change", "field"),
        [
            ({"role": "owner"}, "role"),
            ({"role": "support", "permissions": ["platform.audit.view"]}, "permissions"),
            ({"permissions": ["platform.staff.manage"]}, "permissions"),
            ({"permissions": ["platform.settings.manage"]}, "permissions"),
            ({"permissions": ["platform.ownership.recover"]}, "permissions"),
            ({"permissions": ["made.up"]}, "permissions.0"),
            ({"permissions": None}, "permissions"),
            ({"email": "unknown@example.com"}, "email"),
            ({"email": "inactive@example.com"}, "email"),
        ],
    )
    def test_invalid_appointments(self, as_owner, change, field):
        make_user("person")
        make_user("inactive", is_active=False)
        data = {"email": "person@example.com", "role": "admin", "permissions": []} | change
        response = as_owner.post("/platform/staff/", data)
        assert response.status_code == 400
        assert list(response.json()["error"]["fields"]) == [field]
        assert PlatformStaff.objects.count() == 1

    def test_permissions_must_be_named(self, as_owner):
        make_user("person")
        data = {"email": "person@example.com", "role": "admin"}
        assert "permissions" in as_owner.post("/platform/staff/", data).json()["error"]["fields"]

    def test_owners_cannot_be_touched_through_the_api(self, as_owner, owner):
        second = make_staff("second", "owner")
        for target in (owner, second):
            path = f"/platform/staff/{target.id}/"
            change = as_owner.put(path, {"role": "admin", "permissions": []})
            remove = as_owner.post(f"{path}remove/")
            assert change.json()["error"]["code"] == "owner_protected"
            assert remove.json()["error"]["code"] == "owner_protected"
            appoint = as_owner.post(
                "/platform/staff/",
                {"email": target.user.email, "role": "support", "permissions": []},
            )
            assert appoint.status_code == 409
        assert PlatformStaff.objects.filter(role="owner", is_active=True).count() == 2

    def test_change_without_audit_record_is_undone(self, as_owner, monkeypatch):
        def broken(*args, **kwargs):
            raise RuntimeError

        staff = make_staff("person", "support")
        monkeypatch.setattr("apps.platform_admin.services.record", broken)
        as_owner.client.raise_request_exception = False
        assert as_owner.post(f"/platform/staff/{staff.id}/remove/").status_code == 500
        staff.refresh_from_db()
        assert staff.is_active


class TestSuspension:
    def test_suspend_and_reinstate(self, a, b):
        admin = make_staff("admin", "admin", ["platform.restaurant.manage"])
        browser, member = sign_in(admin.user), sign_in(a.owner)
        path = f"/platform/restaurants/{a.id}"
        assert browser.post(f"{path}/suspend/", {}).status_code == 400  # A reason is required.
        response = browser.post(f"{path}/suspend/", {"reason": "Unpaid fees"})
        assert response.json()["status"] == "suspended"
        assert browser.post(f"{path}/suspend/", {"reason": "Again"}).status_code == 409
        assert member.get(f"/restaurants/{a.id}/").status_code == 403
        assert sign_in(b.owner).get(f"/restaurants/{b.id}/").status_code == 200

        assert browser.post(f"{path}/reinstate/").json()["status"] == "active"
        assert member.get(f"/restaurants/{a.id}/").status_code == 200

        entries = AuditLog.objects.filter(action__startswith="restaurant.").order_by("id")
        assert [(e.action, e.details) for e in entries] == [
            ("restaurant.suspended", {"reason": "Unpaid fees"}),
            ("restaurant.reinstated", {}),
        ]
        assert {(e.actor_id, e.target_id) for e in entries} == {(admin.user_id, a.id)}

        # The restaurant gets its own copy, without learning who on the platform did it.
        with tenant_context(a.id):
            copies = AuditLog.objects.filter(action__startswith="restaurant.").order_by("id")
            assert [(e.action, e.details, e.actor_id, e.ip) for e in copies] == [
                ("restaurant.suspended", {"reason": "Unpaid fees"}, None, None),
                ("restaurant.reinstated", {}, None, None),
            ]

    def test_unknown_restaurant(self, as_owner):
        path = f"/platform/restaurants/{uuid.uuid7()}/suspend/"
        assert as_owner.post(path, {"reason": "x"}).status_code == 404

    def test_suspension_without_audit_record_is_undone(self, a, as_owner, monkeypatch):
        def broken(*args, **kwargs):
            raise RuntimeError

        monkeypatch.setattr("apps.platform_admin.services.record", broken)
        as_owner.client.raise_request_exception = False
        response = as_owner.post(f"/platform/restaurants/{a.id}/suspend/", {"reason": "x"})
        assert response.status_code == 500
        assert Restaurant.objects.get(id=a.id).status == "active"


class TestAuditPage:
    def test_pages_and_filters(self, as_owner, owner):
        person = make_user("person")
        for _ in range(3):
            record(Action.LOGIN, actor=person, target=person)
        record(Action.LOGOUT, actor=person, target=person)

        first = as_owner.get("/platform/audit-log/?limit=3").json()
        second = as_owner.get(f"/platform/audit-log/?limit=3&cursor={first['next_cursor']}").json()
        found = [x["action"] for x in first["results"] + second["results"]]
        assert found == ["auth.logout"] + ["auth.login"] * 3
        assert second["next_cursor"] is None
        assert first["results"][0]["actor"] == {"id": str(person.id), "email": person.email}

        def count(query):
            return len(as_owner.get(f"/platform/audit-log/?{query}").json()["results"])

        assert count("action=auth.logout") == 1
        assert count(f"actor_id={person.id}") == count(f"target_id={person.id}") == 4
        assert count(f"actor_id={owner.user_id}") == 0

    @pytest.mark.parametrize("query", ["cursor=x", "limit=0", "limit=101", "actor_id=x"])
    def test_bad_queries_are_normal_errors(self, as_owner, query):
        assert as_owner.get(f"/platform/audit-log/?{query}").status_code == 400

    @pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
    def test_there_is_no_way_to_write_through_the_api(self, as_owner, method):
        token = as_owner.csrf()
        call = getattr(as_owner.client, method)
        response = call(
            "/api/v1/platform/audit-log/",
            {},
            content_type="application/json",
            headers={"X-CSRFToken": token},
        )
        assert response.status_code == 405


class TestAuditRetention:
    def test_default_change_and_record(self, as_owner, owner):
        path = "/platform/settings/"
        assert as_owner.get(path).json() == {"audit_retention_months": 24}
        assert as_owner.put(path, {"audit_retention_months": 36}).status_code == 200
        as_owner.put(path, {"audit_retention_months": 36})  # No change, so no record.
        assert as_owner.get(path).json() == {"audit_retention_months": 36}
        entry = AuditLog.objects.get(action="platform.setting_changed")
        assert entry.actor_id == owner.user_id
        assert entry.details == {
            "setting": "audit_retention_months",
            "before": "24",
            "after": "36",
        }

    @pytest.mark.parametrize("months", [0, 23, 121, None])
    def test_cannot_go_below_two_years(self, as_owner, months):
        response = as_owner.put("/platform/settings/", {"audit_retention_months": months})
        assert response.status_code == 400

    def test_the_database_enforces_the_minimum_too(self, db):
        with pytest.raises(IntegrityError), transaction.atomic():
            PlatformSettings.objects.create(audit_retention_months=23)
        with pytest.raises(IntegrityError), transaction.atomic():
            PlatformSettings.objects.create(id=2)


class TestOwnerCommand:
    @pytest.fixture(autouse=True)
    def terminal(self, db, monkeypatch):
        self.answers = {"input": [], "password": []}
        monkeypatch.setattr(command.sys.stdin, "isatty", lambda: True, raising=False)
        monkeypatch.setattr("builtins.input", lambda _: self.answers["input"].pop(0))
        monkeypatch.setattr(command.getpass, "getpass", lambda _: self.answers["password"].pop(0))
        monkeypatch.setattr(command.getpass, "getuser", lambda: "server-admin")
        self.monkeypatch = monkeypatch

    def run(self, *args, answers=(), passwords=()):
        self.answers["input"], self.answers["password"] = list(answers), list(passwords)
        out = StringIO()
        call_command("create_platform_owner", *args, stdout=out)
        return out.getvalue()

    def test_creates_the_first_owner(self):
        out = self.run("--email=Boss@Example.com", answers=["Boss"], passwords=[PASSWORD] * 2)
        assert PASSWORD not in out
        browser = Browser()
        assert browser.login("boss@example.com").json()["platform"]["permissions"] == ALL
        entry = AuditLog.objects.order_by("id").first()
        assert (entry.action, entry.source, entry.actor_id) == (
            "platform.owner_created",
            "command",
            None,
        )
        assert entry.details == {"operator": "server-admin", "new_account": True}
        assert entry.target_id == User.objects.get().id

    def test_promotes_an_existing_account_only_after_confirmation(self):
        staff = make_staff("person", "support", SUPPORT_MAX)
        with pytest.raises(CommandError, match="Cancelled"):
            self.run("--email=person@example.com", answers=["no"])
        staff.refresh_from_db()
        assert staff.role == "support"
        self.run("--email=person@example.com", answers=["yes"])
        staff.refresh_from_db()
        assert staff.role == "owner"
        assert not staff.granted_permissions.exists()

    def test_second_owner_needs_an_explicit_choice(self):
        make_staff("first", "owner")
        make_user("second")
        with pytest.raises(CommandError, match="allow-additional"):
            self.run("--email=second@example.com", answers=["yes"])
        with pytest.raises(CommandError):
            self.run("--email=new@example.com", answers=["New"], passwords=[PASSWORD] * 2)
        assert not User.objects.filter(email="new@example.com").exists()
        self.run("--email=second@example.com", "--allow-additional", answers=["yes"])
        assert PlatformStaff.objects.filter(role="owner").count() == 2

    @pytest.mark.parametrize(
        ("email", "answers", "passwords", "message"),
        [
            ("not-an-email", [], [], "valid email"),
            ("a@example.com", [""], [], "name is required"),
            ("a@example.com", ["A"], [PASSWORD, "different"], "not the same"),
            ("a@example.com", ["A"], ["password123"] * 2, "too common"),
            ("inactive@example.com", [], [], "deactivated"),
        ],
    )
    def test_refuses_bad_input(self, email, answers, passwords, message):
        make_user("inactive", is_active=False)
        with pytest.raises(CommandError, match=message):
            self.run(f"--email={email}", answers=answers, passwords=passwords)
        assert not PlatformStaff.objects.exists()
        assert User.objects.count() == 1

    def test_needs_a_terminal_and_never_takes_a_password_argument(self):
        self.monkeypatch.setattr(command.sys.stdin, "isatty", lambda: False, raising=False)
        with pytest.raises(CommandError, match="terminal"):
            self.run("--email=a@example.com")

        def no_input(_):
            raise EOFError

        self.monkeypatch.setattr(command.sys.stdin, "isatty", lambda: True, raising=False)
        self.monkeypatch.setattr("builtins.input", no_input)
        with pytest.raises(CommandError, match="terminal"):
            self.run("--email=a@example.com")
        with pytest.raises(CommandError, match="unrecognized"):
            self.run("--email=a@example.com", "--password=x")


@pytest.mark.django_db(transaction=True)
def test_two_commands_at_once_create_only_one_owner():
    users = [make_user(f"person{i}") for i in range(4)]
    barrier = threading.Barrier(len(users), timeout=20)

    def attempt(user):
        try:
            barrier.wait()
            create_owner(user=user, allow_additional=False, operator="x", new_account=False)
            return 1
        except Conflict:
            return 0
        finally:
            connection.close()

    with ThreadPoolExecutor(len(users)) as pool:
        assert sum(pool.map(attempt, users)) == 1
    assert PlatformStaff.objects.filter(role="owner").count() == 1
