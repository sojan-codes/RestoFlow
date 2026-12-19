"""Two-factor sign-in, plans, one-restaurant installations, monitoring and audit archives."""

import json
import logging
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from io import StringIO
from unittest.mock import patch

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core import mail
from django.core.management import CommandError, call_command
from django.db import DatabaseError, connection, transaction
from django.utils import timezone
from django_tasks_db.models import DBTaskResult

from apps.accounts import two_factor
from apps.accounts.models import RecoveryCode, TwoFactor
from apps.audit import archive
from apps.audit.models import AuditLog
from apps.core.logs import JsonFormatter
from apps.core.management.commands.run_schedule import Schedule
from apps.platform_admin.models import PlatformSettings
from apps.tenancy.models import Plan, Restaurant

from .conftest import PASSWORD, Browser, make_user, run_jobs, sign_in, with_recent_password
from .test_platform_staff import make_staff
from .test_restaurant_access import Actor, code


class Phone:
    """An authenticator app. Goes one step further for each code, because none works twice."""

    def __init__(self, secret):
        self.secret, self.step = secret, two_factor.current_step() - 2

    def code(self):
        self.step += 1
        return two_factor.code_at(self.secret, self.step)


@pytest.fixture
def user(db):
    return make_user("asha", password=PASSWORD)


def switch_on(user):
    browser = with_recent_password(sign_in(user))
    phone = Phone(browser.post("/auth/two-factor/begin/").json()["secret"])
    done = browser.post("/auth/two-factor/confirm/", {"code": phone.code()})
    assert done.status_code == 200, done.json()
    return browser, phone, done.json()["recovery_codes"]


def login(user, **more):
    return Browser().post("/auth/login/", {"email": user.email, "password": PASSWORD, **more})


class TestTwoFactor:
    def test_codes_are_those_of_the_standard(self):
        """The examples of RFC 6238, appendix B, with the last six digits."""
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
        for moment, expected in ((59, "287082"), (1111111109, "081804"), (20000000000, "353130")):
            assert two_factor.code_at(secret, moment // 30) == expected

    def test_signing_in_needs_both(self, user):
        _, phone, _ = switch_on(user)
        first = login(user)
        assert (first.status_code, code(first)) == (401, "code_required")
        assert code(login(user, code="000000")) == "invalid_code"
        assert login(user, code=phone.code()).status_code == 200
        # Without the right password, nothing tells that there is a second step.
        wrong = Browser().post("/auth/login/", {"email": user.email, "password": "x" * 12})
        assert code(wrong) == "invalid_credentials"

    def test_no_code_works_twice(self, user):
        _, phone, _ = switch_on(user)
        used = phone.code()
        assert login(user, code=used).status_code == 200
        assert code(login(user, code=used)) == "invalid_code"

    def test_old_and_future_codes_do_not_work(self, user):
        _, phone, _ = switch_on(user)
        now = two_factor.current_step()
        for step in (now - 5, now + 5):
            assert code(login(user, code=two_factor.code_at(phone.secret, step))) == "invalid_code"

    def test_a_recovery_code_works_once_and_is_told(self, user):
        _, _, codes = switch_on(user)
        assert len(set(codes)) == 10
        assert login(user, code=codes[0].upper()).status_code == 200
        assert code(login(user, code=codes[0])) == "invalid_code"
        assert login(user, code=codes[1].replace("-", "")).status_code == 200
        run_jobs()
        assert [m.subject for m in mail.outbox].count("A recovery code was used") == 2

    def test_nothing_readable_is_stored(self, user):
        _, phone, codes = switch_on(user)
        assert phone.secret not in TwoFactor.objects.get().secret
        stored = set(RecoveryCode.objects.values_list("code_hash", flat=True))
        assert not stored & {c.replace("-", "") for c in codes}
        assert phone.secret not in json.dumps(list(AuditLog.objects.values("details")))

    def test_guessing_is_limited(self, user):
        switch_on(user)
        answers = [login(user, code=f"{n:06d}").status_code for n in range(12)]
        assert answers[0] == 401 and answers[-1] == 429

    def test_it_counts_only_after_a_first_right_code(self, user):
        browser = with_recent_password(sign_in(user))
        browser.post("/auth/two-factor/begin/")
        assert browser.post("/auth/two-factor/confirm/", {"code": "12345"}).status_code == 400
        assert login(user).status_code == 200

    def test_changing_it_needs_the_password_and_a_code(self, user):
        browser = sign_in(user)
        for path in ("begin", "confirm", "off", "recovery-codes"):
            answer = browser.post(f"/auth/two-factor/{path}/", {"code": "123456"})
            assert code(answer) == "password_confirmation_required", path
        browser, phone, _ = switch_on(user)
        assert code(browser.post("/auth/two-factor/begin/")) == "already_on"
        assert browser.post("/auth/two-factor/off/", {"code": "000000"}).status_code == 400
        assert browser.post("/auth/two-factor/off/", {"code": phone.code()}).status_code == 204
        assert login(user).status_code == 200

    def test_new_recovery_codes_end_the_old_ones(self, user):
        browser, _, old = switch_on(user)
        new = browser.post("/auth/two-factor/recovery-codes/").json()["recovery_codes"]
        assert code(login(user, code=old[0])) == "invalid_code"
        assert login(user, code=new[0]).status_code == 200

    def test_the_secret_key_can_change(self, user, settings):
        _, phone, _ = switch_on(user)
        settings.SECRET_KEY_FALLBACKS = [settings.SECRET_KEY]
        settings.SECRET_KEY = "another-key-for-this-test"
        assert login(user, code=phone.code()).status_code == 200
        settings.SECRET_KEY_FALLBACKS = []
        assert code(login(user, code=phone.code())) == "invalid_code"

    def test_the_server_can_reset_it(self, user):
        switch_on(user)
        call_command("reset_two_factor", email=user.email, stdout=StringIO())
        assert login(user).status_code == 200
        assert AuditLog.objects.filter(action="auth.two_factor_reset").count() == 1
        with pytest.raises(CommandError):
            call_command("reset_two_factor", email=user.email)


class TestWhoMustUseIt:
    @pytest.fixture(autouse=True)
    def required(self, settings):
        settings.REQUIRE_TWO_FACTOR = True

    def test_owners(self, a):
        owner = Actor(a.owner, a)
        assert code(owner.get("settings/")) == "two_factor_required"
        assert owner.browser.get("/auth/me/").json()["needs_two_factor"] is True
        switch_on(a.owner)
        assert owner.get("settings/").status_code == 200
        assert owner.browser.get("/auth/me/").json()["needs_two_factor"] is False

    def test_platform_staff(self, db):
        staff = make_staff("boss", "owner").user
        browser = sign_in(staff)
        assert code(browser.get("/platform/staff/")) == "two_factor_required"
        switch_on(staff)
        assert browser.get("/platform/staff/").status_code == 200

    def test_not_employees_or_guests(self, a, user):
        assert Actor(a.waiter, a).get("access/").status_code == 200
        assert sign_in(user).get("/auth/me/").json()["needs_two_factor"] is False

    def test_strangers_learn_nothing(self, a, b):
        assert Actor(b.owner, a).get("settings/").status_code == 404


class TestOwnPassword:
    def test_changing_it_ends_every_other_session(self, user):
        here, elsewhere = Browser(), Browser()
        here.login(user.email)
        elsewhere.login(user.email)
        path, data = "/auth/password/", {"password": "a new battery staple"}
        assert code(here.post(path, data)) == "password_confirmation_required"
        here.post("/auth/confirm-password/", {"password": PASSWORD})
        assert here.post(path, {"password": "short"}).status_code == 400
        assert here.post(path, data).status_code == 204
        assert here.get("/auth/me/").status_code == 200
        assert elsewhere.get("/auth/me/").status_code == 401
        assert Browser().login(user.email).status_code == 401
        assert Browser().login(user.email, "a new battery staple").status_code == 200


def put_on(tenant, **fields):
    plan = Plan.objects.create(name=f"Plan {Plan.objects.count()}", **fields)
    boss = sign_in(make_staff(f"boss-{plan.id}", "owner").user)
    path = f"/platform/restaurants/{tenant.id}/plan/"
    answer = boss.post(path, {"plan_id": str(plan.id)})
    assert answer.status_code == 200 and answer.json()["plan"] == plan.name
    return plan, boss


class TestPlans:
    def test_without_a_plan_everything_is_open(self, a):
        assert Actor(a.owner, a).get("access/").json()["features"] == sorted(Plan.Feature.values)

    def test_features_that_are_left_out(self, a):
        owner = Actor(a.owner, a)
        site = owner.get("site/").json()
        put_on(a, features=["loyalty"])
        assert owner.get("access/").json()["features"] == ["loyalty"]
        assert owner.get("site/").status_code == 200  # What is there can still be seen.
        data = {k: site[k] for k in ("brand_color", "accent_color", "font", "sections", "version")}
        assert code(owner.put("site/", data)) == "plan_limit"
        assert code(owner.put("chat-settings/", {})) == "plan_limit"
        day = timezone.localdate()
        assert code(owner.get(f"reports/finance/?first={day}&last={day}")) == "plan_limit"
        assert owner.get("loyalty/").status_code == 200
        page = Browser().get(f"/public/{a.restaurant.slug}/").json()
        assert page["takes_reservations"] is False
        assert Browser().get(f"/public/{a.restaurant.slug}/chat/").json()["is_enabled"] is False

    def test_someone_without_permission_hears_that_first(self, a):
        put_on(a, features=[])
        assert code(Actor(a.waiter, a).put("site/", {})) == "permission_denied"

    def test_numbers(self, a):
        owner = Actor(a.owner, a)
        put_on(a, max_branches=2, max_members=6)  # It has two branches and six members.
        branch = {"name": "Third", "timezone": "Asia/Kathmandu"}
        assert code(owner.post("branches/", branch)) == "plan_limit"
        role = a.roles["Waiter"]
        assert code(owner.invite("new@example.com", role, a.main)) == "plan_limit"
        put_on(a, max_branches=3, max_members=7)
        assert owner.post("branches/", branch).status_code == 201
        assert owner.invite("new@example.com", role, a.main).status_code == 201
        assert code(owner.post("branches/", branch | {"name": "Fourth"})) == "plan_limit"

    def test_managing_them(self, a):
        plan, boss = put_on(a, features=["chat"])
        data = {"name": "Free", "max_branches": 1, "max_members": None, "features": []}
        first = boss.post("/platform/plans/add/", data | {"is_default": True}).json()
        second = boss.post(
            "/platform/plans/add/", data | {"name": "Other", "is_default": True}
        ).json()
        rows = {p["name"]: p for p in boss.get("/platform/plans/").json()["results"]}
        assert (rows["Free"]["is_default"], rows["Other"]["is_default"]) == (False, True)
        assert rows[plan.name]["restaurants"] == 1
        assert code(boss.post(f"/platform/plans/{plan.id}/remove/")) == "in_use"
        assert boss.post(f"/platform/plans/{first['id']}/remove/").status_code == 204
        changed = boss.put(f"/platform/plans/{second['id']}/", data | {"max_branches": 4})
        assert changed.json()["max_branches"] == 4
        bad = data | {"name": "Bad", "features": ["gold"]}
        assert boss.post("/platform/plans/add/", bad).status_code == 400
        from apps.access.services import create_restaurant

        assert create_restaurant(name="New", slug="new").plan is None

    def test_new_restaurants_get_the_default(self, db):
        from apps.access.services import create_restaurant

        plan = Plan.objects.create(name="Start", is_default=True)
        assert create_restaurant(name="New", slug="new").plan == plan

    def test_restaurants_cannot_choose(self, a):
        plan = Plan.objects.create(name="Gold")
        browser = sign_in(a.owner)
        path = f"/platform/restaurants/{a.id}/plan/"
        assert browser.post(path, {"plan_id": str(plan.id)}).status_code == 403
        admin = make_staff("admin", "admin", ["platform.restaurant.view"]).user
        assert sign_in(admin).get("/platform/plans/").status_code == 200
        assert sign_in(admin).post(path, {"plan_id": str(plan.id)}).status_code == 403
        assert sign_in(admin).post("/platform/plans/add/", {}).status_code == 403


@pytest.mark.django_db(transaction=True)
def test_the_last_branch_is_given_once(a):
    put_on(a, max_branches=3)
    answers = []

    def add(name):
        try:
            data = {"name": name, "timezone": "Asia/Kathmandu"}
            answers.append(Actor(a.owner, a).post("branches/", data).status_code)
        finally:
            connection.close()

    threads = [threading.Thread(target=add, args=(f"B{n}",)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers) == [201, 403, 403, 403]


class TestOneRestaurant:
    def test_the_shared_platform(self, a):
        assert Browser().get("/site-info/").json() == {
            "is_single": False,
            "slug": None,
            "name": None,
        }
        with pytest.raises(CommandError):
            call_command("setup_restaurant", name="X", owner=a.owner.email)

    def test_setting_one_up(self, user, settings):
        settings.SINGLE_RESTAURANT = True
        with pytest.raises(CommandError):
            call_command("setup_restaurant", name="Himal Kitchen", owner="nobody@example.com")
        call_command("setup_restaurant", name="Himal Kitchen", owner=user.email, stdout=StringIO())
        restaurant = Restaurant.objects.get()
        info = Browser().get("/site-info/").json()
        assert info == {"is_single": True, "slug": "himal-kitchen", "name": "Himal Kitchen"}
        me = sign_in(user)
        assert me.get(f"/restaurants/{restaurant.id}/settings/").status_code == 200
        assert Browser().post("/applications/", {}).status_code == 404
        with pytest.raises(CommandError):
            call_command("setup_restaurant", name="Another", owner=user.email)


class TestSchedule:
    def test_everything_has_its_time(self):
        start = datetime(2026, 12, 19, 10, tzinfo=UTC)
        schedule = Schedule(start)
        assert list(schedule.due(start)) == ["housekeeping"]  # Once after a restart.
        seen = []
        for minute in range(1, 24 * 60 + 1):
            seen += schedule.due(start + timedelta(minutes=minute))
        assert seen.count("housekeeping") == 1
        assert seen.count("check_payments") == 288
        assert seen.count("check_system") == 96

    def test_a_restart_late_in_the_evening_cleans_once(self):
        now = datetime(2026, 12, 19, 22, tzinfo=UTC)
        schedule = Schedule(now)
        assert list(schedule.due(now)) == ["housekeeping"]
        assert "housekeeping" not in list(schedule.due(now + timedelta(hours=1)))
        assert "housekeeping" in list(schedule.due(now + timedelta(days=1)))

    def test_one_mail_for_each_problem(self):
        now = datetime(2026, 12, 19, tzinfo=UTC)
        schedule, hour = Schedule(now), timedelta(hours=1)
        assert schedule.should_mail("disk", now)
        assert not schedule.should_mail("disk", now + hour)
        assert schedule.should_mail("redis", now + hour)
        assert schedule.should_mail("redis", now + 13 * hour)


def test_waiting_for_live_events_is_shorter_than_the_limit_for_answers():
    """Otherwise every quiet WebSocket breaks, which only shows with a real Redis."""
    from channels_redis.core import RedisChannelLayer

    code = (
        "import os, json; os.environ['REDIS_URL'] = 'redis://127.0.0.1:1/0';"
        "from config.settings import base;"
        "print(json.dumps(base.CHANNEL_LAYERS['default']['CONFIG']))"
    )
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    [host] = json.loads(found.stdout)["hosts"]
    assert host["socket_timeout"] > RedisChannelLayer.brpop_timeout


class TestMonitoring:
    def test_a_healthy_system(self, db):
        call_command("housekeeping", verbosity=0)
        with patch("apps.platform_admin.system._free_disk", return_value=0.5):
            out = StringIO()
            call_command("check_system", stdout=out)
        assert json.loads(out.getvalue())["ok"] is True

    def test_problems_are_found_and_mailed(self, db, settings):
        settings.ALERT_EMAIL = "ops@example.com"
        long_ago = timezone.now() - timedelta(days=3)
        PlatformSettings.objects.create(id=1, last_housekeeping_at=long_ago)
        make_user("late")
        Browser().post("/auth/register/", {"email": "new@example.com"})
        DBTaskResult.objects.update(run_after=long_ago)
        with patch("apps.platform_admin.system._free_disk", return_value=0.02):
            with pytest.raises(CommandError):
                call_command("check_system", "--mail", stdout=StringIO())
        [message] = mail.outbox
        for word in ("worker", "cleanup", "disk"):
            assert word in message.body

    def test_redis_that_is_gone(self, db, settings):
        settings.REDIS_URL = "redis://127.0.0.1:1/0"
        with patch(
            "apps.platform_admin.system.get_channel_layer", side_effect=ConnectionError("gone")
        ):
            from apps.platform_admin.system import status

            assert status()["live_events"] is False

    def test_only_the_platform_owner_sees_it(self, db):
        assert sign_in(make_staff("o", "owner").user).get("/platform/system/").status_code == 200
        admin = make_staff("admin", "admin", ["platform.restaurant.view"]).user
        assert sign_in(admin).get("/platform/system/").status_code == 403

    def test_logs_are_json_and_hold_no_request(self):
        entry = logging.LogRecord("x", logging.ERROR, "", 0, "Broken %s", ("thing",), None)
        entry.request = "secret-token"
        line = JsonFormatter().format(entry)
        assert json.loads(line)["message"] == "Broken thing"
        assert "secret-token" not in line


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class TestArchive:
    """The database roles are rehearsed by scripts/rehearse.py, because tests cannot make any."""

    def write(self, folder, name, previous, rows, key):
        data = archive.pack(rows, key.public_key())
        (folder / f"{name}-platform.audit").write_bytes(data)
        manifest = {
            "month": name,
            "records": len(rows),
            "previous": previous,
            "files": [
                {
                    "name": f"{name}-platform.audit",
                    "records": len(rows),
                    "sha256": archive.digest(data),
                }
            ],
        }
        path = folder / f"manifest-{name}.json"
        path.write_bytes(json.dumps(manifest).encode())
        return archive.digest(path.read_bytes())

    def test_only_the_private_key_opens_it(self, key):
        rows = [{"id": "1", "details": {"reason": "नमस्ते"}}]
        data = archive.pack(rows, key.public_key())
        assert b"reason" not in data
        assert archive.unpack(data, key) == rows
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        with pytest.raises(ValueError):
            archive.unpack(data, other)
        with pytest.raises(InvalidTag):
            archive.unpack(data[:-1] + bytes([data[-1] ^ 1]), key)

    def test_changes_to_an_archive_show(self, tmp_path, key):
        first = self.write(tmp_path, "2020-01", "", [{"id": "1"}], key)
        self.write(tmp_path, "2020-02", first, [{"id": "2"}], key)
        assert archive.check_chain(tmp_path) == []
        (tmp_path / "2020-01-platform.audit").write_bytes(b"x")
        assert archive.check_chain(tmp_path) == ["2020-01-platform.audit was changed"]
        (tmp_path / "manifest-2020-01.json").unlink()
        assert "does not follow" in archive.check_chain(tmp_path)[0]

    def test_which_month_is_next(self, db):
        now = datetime(2026, 12, 19, tzinfo=UTC)
        assert archive.next_month(now) is None
        with connection.cursor() as cursor:
            for moment in ("2024-11-30 23:00+00", "2024-12-01 00:00+00"):
                cursor.execute(
                    "INSERT INTO audit_auditlog (id, created_at, action, source, target_type,"
                    " details) VALUES (gen_random_uuid(), %s, 'x', 'api', '', '{}')",
                    [moment],
                )
        assert archive.next_month(now) == (
            datetime(2024, 11, 1, tzinfo=UTC),
            datetime(2024, 12, 1, tzinfo=UTC),
        )
        PlatformSettings.objects.update_or_create(id=1, defaults={"audit_retention_months": 30})
        assert archive.next_month(now) is None

    def test_the_app_itself_can_never_do_it(self, db, tmp_path, key):
        period = datetime(2020, 1, 1, tzinfo=UTC), datetime(2020, 2, 1, tzinfo=UTC)
        with pytest.raises(archive.ArchiveError):
            archive.archive_month(*period, tmp_path, key.public_key())
        assert list(tmp_path.iterdir()) == []
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("DELETE FROM audit_auditlog WHERE created_at < '2021-01-01'")
