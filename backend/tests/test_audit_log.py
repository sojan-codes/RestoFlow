import json
import uuid
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.db import DatabaseError, connection, transaction
from django.utils import timezone
from django_tasks_db.models import DBTaskResult

from apps.accounts.models import User
from apps.accounts.tokens import make_registration_token, make_reset_token
from apps.audit import middleware
from apps.audit.log import DETAILS, Action, record
from apps.audit.models import AppendOnlyError, AuditLog
from apps.tenancy.context import tenant_context

from .conftest import PASSWORD, Browser, make_user, run_jobs

REFUSED = "can only be added to"


@pytest.fixture
def user(db):
    return make_user("asha", password=PASSWORD)


def run(sql, params=None):
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall() if cursor.description else cursor.rowcount


def actions():
    return list(AuditLog.objects.order_by("id").values_list("action", flat=True))


class TestAppendOnly:
    @pytest.fixture(autouse=True)
    def entry(self, user):
        self.entry = record(Action.LOGIN, actor=user, target=user)

    @pytest.mark.parametrize(
        "sql",
        [
            "UPDATE audit_auditlog SET action = 'x'",
            "UPDATE audit_auditlog SET action = 'x' WHERE false",
            "DELETE FROM audit_auditlog",
            "TRUNCATE audit_auditlog",
            "INSERT INTO audit_auditlog SELECT * FROM audit_auditlog"
            " ON CONFLICT (id) DO UPDATE SET action = 'x'",
            "MERGE INTO audit_auditlog a USING (SELECT 1) s ON true WHEN MATCHED THEN DELETE",
        ],
    )
    def test_postgresql_refuses_any_change_even_for_the_table_owner(self, sql):
        with pytest.raises(DatabaseError, match=REFUSED):
            run(sql)
        assert actions() == ["auth.login"]

    def test_refused_inside_a_restaurant_too(self, a):
        with tenant_context(a.id), pytest.raises(DatabaseError, match=REFUSED):
            run("DELETE FROM audit_auditlog")

    def test_django_refuses_before_asking_the_database(self):
        everything = AuditLog.objects.all()
        for attempt in (
            self.entry.save,
            self.entry.delete,
            everything.delete,
            lambda: everything.update(action="x"),
            lambda: everything.bulk_update([self.entry], ["action"]),
            lambda: AuditLog.objects.update_or_create(id=self.entry.id, defaults={"action": "x"}),
        ):
            with pytest.raises(AppendOnlyError):
                attempt()
        assert actions() == ["auth.login"]

    def test_existing_record_cannot_be_replaced_by_saving_a_copy(self):
        with pytest.raises(DatabaseError), transaction.atomic():
            AuditLog(id=self.entry.id, action="x", source="api").save()
        assert actions() == ["auth.login"]

    def test_records_survive_deleting_the_person(self, user):
        User.objects.filter(id=user.id).delete()
        entry = AuditLog.objects.select_related("actor").get()
        assert (entry.actor, entry.actor_id, entry.target_id) == (None, user.id, user.id)

    def test_housekeeping_leaves_the_log_alone(self):
        call_command("housekeeping", verbosity=0)
        assert actions() == ["auth.login"]

    def test_time_comes_from_the_database(self):
        self.entry.refresh_from_db()
        assert abs(self.entry.created_at - timezone.now()) < timedelta(minutes=1)


class TestRestaurantEventsStaySeparate:
    def test_each_side_sees_only_its_own(self, a, b, user):
        for tenant in (a, b):
            with tenant_context(tenant.id):
                record(Action.ACCESS_DENIED, actor=tenant.waiter, restaurant_id=tenant.id)
        record(Action.LOGIN, actor=user)
        assert actions() == ["auth.login"]
        for tenant in (a, b):
            with tenant_context(tenant.id):
                assert [e.restaurant_id for e in AuditLog.objects.all()] == [tenant.id]

    def test_records_cannot_be_filed_under_someone_else(self, a, b):
        with tenant_context(a.id):
            for wrong in (b.id, None):
                with pytest.raises(DatabaseError, match="row-level"), transaction.atomic():
                    record(Action.LOGIN, actor=None, restaurant_id=wrong)
        with pytest.raises(DatabaseError, match="row-level"), transaction.atomic():
            record(Action.LOGIN, actor=None, restaurant_id=a.id)

    def test_plain_sql_cannot_misfile_records_either(self, a, b):
        """Django reads each new row back, so the reading rule alone would stop it above."""
        insert = (
            "INSERT INTO audit_auditlog (id, action, source, target_type, details,"
            " restaurant_id) VALUES (%s, 'x', 'api', '', '{}', %s)"
        )
        with pytest.raises(DatabaseError, match="row-level"):
            run(insert, [uuid.uuid7(), a.id])
        assert run(insert, [uuid.uuid7(), None]) == 1
        with tenant_context(a.id):
            for wrong in (b.id, None):
                with pytest.raises(DatabaseError, match="row-level"):
                    run(insert, [uuid.uuid7(), wrong])
            assert run(insert, [uuid.uuid7(), a.id]) == 1

    def test_policies_are_exactly_these(self, db):
        policies = run(
            "SELECT cmd, qual IS NOT NULL, with_check IS NOT NULL FROM pg_policies"
            " WHERE tablename = 'audit_auditlog' ORDER BY cmd"
        )
        assert policies == [
            ("DELETE", True, False),
            ("INSERT", False, True),
            ("SELECT", True, False),
            ("SELECT", True, False),
        ]
        # Deleting, and reading across restaurants, only for the archiver and only what is old.
        archiver = run(
            "SELECT cmd, qual FROM pg_policies WHERE tablename = 'audit_auditlog'"
            " AND policyname LIKE 'audit_archive_%%' ORDER BY cmd"
        )
        assert [cmd for cmd, _ in archiver] == ["DELETE", "SELECT"]
        for _, condition in archiver:
            assert condition == (
                "((CURRENT_USER = 'rms_archiver'::name) AND"
                " (created_at < (now() - '2 years'::interval)))"
            )
        assert run(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
            " WHERE relname = 'audit_auditlog'"
        ) == [(True, True)]


class TestDetailsAreLimited:
    @pytest.mark.parametrize(
        ("action", "details"),
        [
            (Action.LOGIN, {"password": "x"}),
            (Action.PASSWORD_RESET, {"token": "x"}),
            (Action.ACCESS_DENIED, {"reason": "x", "body": "x"}),
            (Action.RESTAURANT_SUSPENDED, {"reason": "x" * 501}),
            (Action.RESTAURANT_SUSPENDED, {"reason": {"nested": "x"}}),
        ],
    )
    def test_unplanned_details_are_an_error(self, db, action, details):
        with pytest.raises(ValueError):
            record(action, actor=None, **details)
        assert actions() == []

    def test_unknown_actions_are_an_error(self, db):
        with pytest.raises(ValueError):
            record("made.up", actor=None)

    def test_no_planned_detail_is_named_like_a_secret(self):
        names = {name for allowed in DETAILS.values() for name in allowed}
        words = "password token secret cookie session email key link person".split()
        assert not [n for n in names if any(word in n for word in words)]

    def test_application_decisions_can_be_recorded(self, db):
        """Nothing produces these until applications exist (Phase 1, step 5)."""
        target = ("restaurantapplication", uuid.uuid7())
        record(Action.APPLICATION_APPROVED, actor=None, target=target)
        record(Action.APPLICATION_REJECTED, actor=None, target=target, reason="Incomplete")
        assert actions() == ["application.approved", "application.rejected"]


class TestAuthenticationEvents:
    def test_sign_in_and_out(self, user):
        browser = Browser(REMOTE_ADDR="203.0.113.9")
        browser.login(user.email)
        browser.post("/auth/logout/")
        login, logout = AuditLog.objects.order_by("id")
        for entry, action in ((login, "auth.login"), (logout, "auth.logout")):
            assert (entry.action, entry.source) == (action, "api")
            assert entry.actor_id == entry.target_id == user.id
            assert (entry.target_type, entry.ip) == ("user", "203.0.113.9")

    def test_failures_name_the_account_but_nobody_as_actor(self, user):
        Browser().login(user.email, "wrong")
        Browser().login("nobody@example.com")
        known, unknown = AuditLog.objects.order_by("id")
        assert known.action == unknown.action == "auth.login_failed"
        assert (known.actor_id, known.target_id) == (None, user.id)
        assert (unknown.actor_id, unknown.target_id) == (None, None)

    def test_a_block_is_recorded_once(self, user):
        browser = Browser()
        for _ in range(14):
            browser.login(user.email, "wrong")
        assert actions() == ["auth.login_failed"] * 10 + ["auth.login_blocked"]
        blocked = AuditLog.objects.latest("id")
        assert (blocked.target_id, blocked.details) == (user.id, {"limit": "login.account"})

    def test_registration_and_reset(self, db):
        browser = Browser()
        browser.post(
            "/auth/register/confirm/",
            {
                "token": make_registration_token("new@example.com"),
                "full_name": "New",
                "password": PASSWORD,
            },
        )
        new = User.objects.get()
        browser.post(
            "/auth/password-reset/confirm/",
            {"token": make_reset_token(new), "password": "another long secret"},
        )
        assert actions() == ["auth.registered", "auth.password_reset"]
        assert {e.actor_id for e in AuditLog.objects.all()} == {new.id}

    def test_no_secret_or_typed_text_is_ever_stored(self, user):
        """Goes through every account endpoint, then searches the whole log."""
        browser = Browser()
        typed = "typed-in-the-wrong-box@example.com"
        registration = make_registration_token("new@example.com")
        reset = make_reset_token(user)
        new_password = "another long secret"
        browser.login(typed, "wrong secret")
        browser.post(f"/auth/login/?token={reset}", {"email": user.email, "password": "wrong two"})
        browser.post("/auth/password-reset/", {"email": user.email})
        browser.post(
            "/auth/register/confirm/",
            {"token": registration, "full_name": "New", "password": PASSWORD},
        )
        browser.post("/auth/password-reset/confirm/", {"token": reset, "password": new_password})
        browser.login(user.email, new_password)
        csrf, session = browser.csrf(), browser.session_id()
        browser.get(f"/platform/staff/?token={reset}")
        browser.post("/auth/logout/")
        run_jobs()
        assert DBTaskResult.objects.filter(status="SUCCESSFUL").exists()

        user.refresh_from_db()
        stored = json.dumps(run("SELECT to_jsonb(a)::text FROM audit_auditlog a"))
        assert len(actions()) == 7
        for secret in (
            typed, registration, reset, PASSWORD, new_password, "wrong secret", "wrong two",
            csrf, session, user.password, browser.client.cookies["device"].value,
        ):  # fmt: skip
            assert secret not in stored

    def test_failed_sign_in_is_not_undone_with_the_request(self, user, monkeypatch):
        """A sign-in without a record must not happen either."""

        def broken(*args, **kwargs):
            raise RuntimeError

        monkeypatch.setattr("apps.accounts.views.record", broken)
        browser = Browser()
        browser.client.raise_request_exception = False
        assert browser.login(user.email).status_code == 500
        assert browser.get("/auth/me/").status_code == 401


class TestDeniedAccess:
    def sign_in(self, person):
        browser = Browser()
        browser.client.force_login(person)
        return browser

    def test_outsider_is_a_platform_event(self, a, b):
        self.sign_in(b.waiter).get(f"/restaurants/{a.id}/branches/")
        entry = AuditLog.objects.get()
        assert (entry.action, entry.actor_id) == ("access.denied", b.waiter.id)
        assert (entry.target_type, entry.target_id) == ("restaurant", a.id)
        assert entry.details == {
            "reason": "not_a_member",
            "method": "GET",
            "route": "api/v1/restaurants/<uuid:restaurant_id>/branches/",
        }
        with tenant_context(a.id):
            assert not AuditLog.objects.exists()

    def test_member_is_the_restaurants_own_event(self, a):
        """Recorded although the refused request itself was rolled back."""
        self.sign_in(a.waiter).get(f"/restaurants/{a.id}/branches/{a.second.id}/")
        assert actions() == []  # Platform staff do not see it.
        with tenant_context(a.id):
            entry = AuditLog.objects.get()
        assert (entry.actor_id, entry.restaurant_id) == (a.waiter.id, a.id)
        assert entry.details["reason"] == "permission_denied"
        assert entry.ip is None  # An owner need not know where their staff are.

    def test_platform_endpoint_and_csrf(self, user):
        browser = self.sign_in(user)
        browser.get("/platform/staff/")
        browser.post("/auth/logout/", token="")
        reasons = [e.details["reason"] for e in AuditLog.objects.order_by("id")]
        assert reasons == ["permission_denied", "csrf_failed"]

    def test_visitors_and_allowed_requests_are_not_recorded(self, a):
        Browser().get("/platform/staff/")
        Browser().post("/auth/login/", {}, token="")
        self.sign_in(a.owner).get(f"/restaurants/{a.id}/")
        assert actions() == []

    def test_one_person_cannot_flood_the_log(self, user, monkeypatch):
        monkeypatch.setattr(middleware, "DENIALS_PER_HOUR", 3)
        browser = self.sign_in(user)
        codes = {browser.get("/platform/staff/").status_code for _ in range(6)}
        assert codes == {403}
        assert len(actions()) == 3


@pytest.mark.django_db(transaction=True)
def test_migration_can_be_undone_and_reapplied():
    def protection():
        return run(
            "SELECT (SELECT count(*) FROM pg_policies WHERE tablename = 'audit_auditlog'),"
            " (SELECT count(*) FROM pg_trigger"
            "  WHERE tgname LIKE 'append_only%%' AND tgrelid = to_regclass('audit_auditlog')),"
            " (SELECT count(*) FROM pg_proc WHERE proname = 'audit_refuse_change')"
        )

    def granted_to_everyone():
        rows = run(
            "SELECT a.privilege_type FROM pg_class c, aclexplode(c.relacl) a"
            " WHERE c.relname = 'audit_auditlog' AND a.grantee = 0"
        )
        return {row[0] for row in rows}

    assert protection() == [(4, 2, 1)]
    defaults = "ALTER DEFAULT PRIVILEGES IN SCHEMA public {} ON TABLES {} PUBLIC"
    try:
        call_command("migrate", "audit", "zero", verbosity=0)
        call_command("migrate", "platform_admin", "zero", verbosity=0)
        assert protection() == [(0, 0, 0)]
        # As in production, where default privileges give the app's role these rights.
        run(defaults.format("GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE", "TO"))
        call_command("migrate", "audit", verbosity=0)
        assert granted_to_everyone() == {"SELECT", "INSERT"}
        call_command("migrate", "audit", "zero", verbosity=0)
    finally:
        run(defaults.format("REVOKE ALL", "FROM"))
        call_command("migrate", verbosity=0)
    assert protection() == [(4, 2, 1)]
