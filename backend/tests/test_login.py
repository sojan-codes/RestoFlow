import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth.hashers import Argon2PasswordHasher
from django.contrib.sessions.models import Session
from django.db import connection
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.exceptions import Throttled

from apps.access.models import Membership
from apps.accounts import login_limits
from apps.core import ratelimit
from apps.core.models import RateLimit
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .conftest import PASSWORD, Browser, make_user


@pytest.fixture
def user(db):
    return make_user("asha", password=PASSWORD)


def count_calls(method):
    """Watch the password hasher without changing what it does."""
    original = getattr(Argon2PasswordHasher, method)
    return patch.object(Argon2PasswordHasher, method, autospec=True, side_effect=original)


def end_waiting_time():
    RateLimit.objects.update(resets_at=timezone.now() - timedelta(seconds=1))


class TestSigningIn:
    def test_success_returns_only_safe_details(self, user):
        browser = Browser()
        response = browser.login(user.email)
        assert response.status_code == 200
        assert response.json() == {
            "id": str(user.id),
            "email": "asha@example.com",
            "full_name": "asha",
            "has_two_factor": False,
            "needs_two_factor": False,
            "platform": None,
            "restaurants": [],
        }
        assert "no-store" in response["Cache-Control"]
        assert browser.get("/auth/me/").json() == response.json()

    def test_email_case_does_not_matter(self, user):
        assert Browser().login("ASHA@Example.com").status_code == 200

    def test_all_failures_look_the_same_and_cost_the_same(self, user):
        """Otherwise the answer, or its timing, would reveal which emails are registered."""
        make_user("inactive", password=PASSWORD, is_active=False)
        make_user("no-password")
        answers, work = set(), set()
        for email, password in [
            (user.email, "wrong password"),
            ("nobody@example.com", PASSWORD),
            ("inactive@example.com", PASSWORD),
            ("no-password@example.com", PASSWORD),
        ]:
            with count_calls("encode") as encode, count_calls("verify") as verify:
                response = Browser().login(email, password)
            answers.add((response.status_code, response.content))
            work.add(encode.call_count + verify.call_count)
        assert len(answers) == 1
        assert answers.pop()[0] == 401
        assert work == {1}

    def test_session_id_and_csrf_token_are_replaced(self, user):
        """So an ID planted in the browser beforehand is worthless after signing in."""
        browser = Browser()
        planted = browser.client.session
        planted["planted"] = True
        planted.save()
        browser.client.cookies[settings.SESSION_COOKIE_NAME] = planted.session_key
        csrf_before = browser.csrf()
        browser.login(user.email)
        assert browser.session_id() != planted.session_key
        assert not Session.objects.filter(session_key=planted.session_key).exists()
        assert browser.post("/auth/logout/", token=csrf_before).status_code == 403

    def test_cookie_flags(self, user):
        browser = Browser()
        browser.login(user.email)
        for name in [settings.SESSION_COOKIE_NAME, settings.CSRF_COOKIE_NAME, "device"]:
            cookie = browser.client.cookies[name]
            assert cookie["httponly"], name
            assert cookie["samesite"] == "Lax", name

    @pytest.mark.parametrize("body", [{}, {"email": "x"}, {"email": ["a"], "password": {}}, []])
    def test_malformed_input_is_a_normal_error(self, db, body):
        response = Browser().post("/auth/login/", body)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "invalid"
        assert response.json()["error"]["fields"]


class TestCsrf:
    @pytest.mark.parametrize(
        "path",
        [
            "/auth/login/",
            "/auth/register/",
            "/auth/register/confirm/",
            "/auth/password-reset/",
            "/auth/password-reset/confirm/",
        ],
    )
    def test_public_posts_need_the_token(self, db, path):
        browser = Browser()
        assert browser.post(path, {}, token="").status_code == 403
        assert browser.post(path, {}, token="x" * 64).status_code == 403
        assert browser.post(path, {}).status_code == 400  # Token accepted, content is not.

    def test_another_site_is_refused_even_with_a_token(self, user):
        response = Browser().post(
            "/auth/login/",
            {"email": user.email, "password": PASSWORD},
            headers={"Origin": "https://evil.example"},
        )
        assert response.status_code == 403


class TestSessions:
    def test_sign_out_ends_the_session_on_the_server(self, user):
        browser = Browser()
        browser.login(user.email)
        stolen = browser.session_id()
        assert browser.post("/auth/logout/").status_code == 204
        thief = Browser()
        thief.client.cookies[settings.SESSION_COOKIE_NAME] = stolen
        assert thief.get("/auth/me/").status_code == 401

    def test_signed_out_visitors_get_401(self, db):
        browser = Browser()
        assert browser.get("/auth/me/").status_code == 401
        assert browser.post("/auth/logout/").status_code == 401
        assert browser.get("/auth/me/").json()["error"]["code"] == "not_authenticated"

    def test_session_ends_at_a_fixed_time_even_if_used(self, user):
        browser = Browser()
        browser.login(user.email)
        session = Session.objects.get(session_key=browser.session_id())
        ends_at = session.expire_date
        lifetime = ends_at - timezone.now()
        assert timedelta(hours=11, minutes=59) < lifetime <= timedelta(hours=12)

        store = browser.client.session
        store["later change"] = True
        store.save()
        session.refresh_from_db()
        assert session.expire_date == ends_at

        Session.objects.update(expire_date=timezone.now() - timedelta(seconds=1))
        assert browser.get("/auth/me/").status_code == 401

    def test_deactivating_a_person_ends_their_access(self, user):
        browser = Browser()
        browser.login(user.email)
        user.is_active = False
        user.save()
        assert browser.get("/auth/me/").status_code == 401


class TestLimits:
    def test_guessing_stops_even_for_the_right_password(self, user):
        browser = Browser()
        codes = [browser.login(user.email, "wrong").status_code for _ in range(10)]
        assert codes == [401] * 10
        response = browser.login(user.email)
        assert response.status_code == 429
        assert 0 < int(response["Retry-After"]) <= 15 * 60
        assert response.json()["error"]["code"] == "throttled"
        end_waiting_time()
        assert browser.login(user.email).status_code == 200

    def test_unknown_emails_are_limited_the_same_way(self, db):
        browser = Browser()
        codes = [browser.login("nobody@example.com").status_code for _ in range(11)]
        assert codes == [401] * 10 + [429]

    def test_more_attempts_do_not_extend_the_wait(self, user):
        def end_times():
            return dict(RateLimit.objects.values_list("key", "resets_at"))

        browser = Browser()
        browser.login(user.email, "wrong")
        first = end_times()
        codes = [browser.login(user.email, "wrong").status_code for _ in range(11)]
        assert codes[-1] == 429
        assert end_times() == first

    def test_success_clears_the_count(self, user):
        for _ in range(2):
            browser = Browser()
            for _ in range(9):
                browser.login(user.email, "wrong")
            assert browser.login(user.email).status_code == 200

    def test_attacker_cannot_lock_out_a_known_browser(self, user):
        own = Browser()
        own.login(user.email)
        own.post("/auth/logout/")
        attacker = Browser()
        for _ in range(11):
            last = attacker.login(user.email, "wrong")
        assert last.status_code == 429
        assert own.login(user.email).status_code == 200
        assert attacker.login(user.email).status_code == 429  # And that did not help them.

    def test_known_browser_is_limited_too(self, user):
        browser = Browser()
        browser.login(user.email)
        codes = [browser.login(user.email, "wrong").status_code for _ in range(11)]
        assert codes == [401] * 10 + [429]

    def test_device_cookie_is_useless_for_other_accounts_or_when_forged(self, user):
        victim = make_user("victim", password=PASSWORD)
        attacker = Browser()
        attacker.login(user.email)
        good = attacker.client.cookies["device"].value
        for value in (good, good[:-2] + "xx", "junk", ""):
            RateLimit.objects.all().delete()
            for _ in range(10):
                attacker.client.cookies["device"] = value
                attacker.login(victim.email, "wrong")
            assert Browser().login(victim.email).status_code == 429, value

    def test_one_address_cannot_try_many_accounts(self, db, monkeypatch):
        monkeypatch.setattr(login_limits, "PER_ADDRESS", 5)
        browser = Browser()
        codes = [browser.login(f"user{i}@example.com").status_code for i in range(6)]
        assert codes == [401] * 5 + [429]
        other = Browser(REMOTE_ADDR="203.0.113.9")
        assert other.login("user9@example.com").status_code == 401

    def test_stored_counters_contain_no_email_or_address(self, user):
        Browser().login(user.email, "wrong")
        keys = list(RateLimit.objects.values_list("key", flat=True))
        assert len(keys) == 2
        assert all(len(key) == 64 and "asha" not in key and "127" not in key for key in keys)

    @pytest.mark.django_db(transaction=True)
    def test_parallel_attempts_cannot_slip_through(self):
        barrier = threading.Barrier(10, timeout=20)

        def attempt(_):
            passed = 0
            try:
                barrier.wait()
                for _ in range(5):
                    try:
                        ratelimit.hit("test", "same", limit=10, window=timedelta(minutes=1))
                        passed += 1
                    except Throttled:
                        pass
            finally:
                connection.close()
            return passed

        with ThreadPoolExecutor(10) as pool:
            assert sum(pool.map(attempt, range(10))) == 10


@pytest.mark.parametrize(
    ("proxies", "forwarded", "expected"),
    [
        (0, "1.1.1.1", "10.0.0.1"),  # No proxy of ours: the header is only a claim.
        (1, "6.6.6.6, 1.1.1.1", "1.1.1.1"),  # 6.6.6.6 was sent by the visitor.
        (2, "6.6.6.6, 1.1.1.1, 10.0.0.2", "1.1.1.1"),
        (2, "1.1.1.1", "10.0.0.1"),  # Did not pass through both proxies.
        (1, "", "unknown"),
        (1, "nonsense", "unknown"),
        (1, "2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
        (1, "::ffff:1.1.1.1", "1.1.1.1"),
        (1, "fe80::1%eth0", "fe80::/64"),
    ],
)
def test_client_address(settings, proxies, forwarded, expected):
    settings.TRUSTED_PROXY_COUNT = proxies
    request = RequestFactory().get("/", REMOTE_ADDR="10.0.0.1", HTTP_X_FORWARDED_FOR=forwarded)
    assert ratelimit.client_address(request) == expected


class TestSigningInKeepsRestaurantsApart:
    """The Step 1 rules, reached through a real sign-in instead of a test shortcut."""

    def test_only_own_restaurants_are_listed(self, a, b):
        a.owner.set_password(PASSWORD)
        a.owner.save()
        browser = Browser()
        listed = browser.login(a.owner.email).json()["restaurants"]
        assert listed == [
            {
                "id": str(a.id),
                "name": "Restaurant a",
                "slug": "restaurant-a",
                "status": "active",
                "is_owner": True,
            }
        ]
        with tenant_context(b.id):
            extra = Membership.objects.create(restaurant=b.restaurant, user=a.owner)
        names = [(x["name"], x["is_owner"]) for x in browser.get("/auth/me/").json()["restaurants"]]
        assert names == [("Restaurant a", True), ("Restaurant b", False)]
        with tenant_context(b.id):
            Membership.objects.filter(id=extra.id).update(status="suspended")
        assert len(browser.get("/auth/me/").json()["restaurants"]) == 1

    def test_suspended_restaurant_is_listed_but_closed(self, a):
        a.owner.set_password(PASSWORD)
        a.owner.save()
        with tenant_context(a.id):
            Restaurant.objects.filter(id=a.id).update(status="suspended")
        browser = Browser()
        assert browser.login(a.owner.email).json()["restaurants"][0]["status"] == "suspended"
        assert browser.get(f"/restaurants/{a.id}/").status_code == 403

    def test_access_follows_sign_in_and_sign_out(self, a, b):
        a.waiter.set_password(PASSWORD)
        a.waiter.save()
        browser = Browser()
        own, second, foreign = (
            f"/restaurants/{a.id}/branches/{a.main.id}/",
            f"/restaurants/{a.id}/branches/{a.second.id}/",
            f"/restaurants/{b.id}/branches/{b.main.id}/",
        )
        assert [browser.get(p).status_code for p in (own, second, foreign)] == [401] * 3
        browser.login(a.waiter.email)
        assert [browser.get(p).status_code for p in (own, second, foreign)] == [200, 403, 404]
        browser.post("/auth/logout/")
        assert [browser.get(p).status_code for p in (own, second, foreign)] == [401] * 3


class TestProductionSettings:
    GOOD = {
        "DJANGO_ALLOWED_HOSTS": "example.com",
        "REDIS_URL": "redis://127.0.0.1:6379/0",
        "FRONTEND_URL": "https://example.com",
        "DEFAULT_FROM_EMAIL": "noreply@example.com",
        "EMAIL_URL": "smtp+tls://user:pw@smtp.example.com:587",
        "DJANGO_TRUSTED_PROXY_COUNT": "1",
        "PRIVATE_FILES_ROOT": "/srv/rms/private",
        "PUBLIC_FILES_ROOT": "/srv/rms/public",
    }

    def load(self, **changes):
        values = {k: v for k, v in (self.GOOD | changes).items() if v is not None}
        env = {k: v for k, v in os.environ.items() if k not in self.GOOD} | values
        code = (
            # Or a value in backend/.env would stand in for the one that is missing.
            "import environ; environ.Env.read_env = lambda *a, **k: None;"
            "import config.settings.prod as s;"
            "print(s.SESSION_COOKIE_NAME, s.SESSION_COOKIE_SECURE,"
            "s.CSRF_COOKIE_SECURE, s.SESSION_COOKIE_HTTPONLY, s.EMAIL_USE_TLS, s.DEBUG)"
        )
        return subprocess.run(
            [sys.executable, "-c", code],
            env=env,
            cwd=settings.BASE_DIR,
            capture_output=True,
            text=True,
        )

    def test_cookies_are_secure(self):
        assert self.load().stdout.split() == ["__Host-sessionid"] + ["True"] * 4 + ["False"]

    @pytest.mark.parametrize("name", list(GOOD))
    def test_refuses_to_start_without(self, name):
        assert self.load(**{name: None}).returncode != 0

    def test_refuses_links_without_https(self):
        assert "https" in self.load(FRONTEND_URL="http://example.com").stderr
