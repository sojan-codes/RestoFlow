import time

import pytest

from apps.audit.models import AuditLog
from apps.core.models import RateLimit

from .conftest import PASSWORD, Browser, make_user, sign_in, with_recent_password
from .test_restaurant_access import snapshot

REQUIRED = "password_confirmation_required"


@pytest.fixture
def owner(a):
    a.owner.set_password(PASSWORD)
    a.owner.save()
    browser = Browser()
    browser.login(a.owner.email)
    return browser


def confirm(browser, password=PASSWORD):
    return browser.post("/auth/confirm-password/", {"password": password})


def error(response):
    return response.json()["error"]["code"]


def sensitive(a, browser):
    """Every request that needs a recent password, from a restaurant owner."""
    base = f"/restaurants/{a.id}"
    new = {"email": "x@example.com", "confirm_name": "Restaurant a"}
    return [
        browser.post(f"{base}/owners/invite/", new),
        browser.post(f"{base}/owners/transfer/", new),
        browser.post(f"{base}/owners/{a.id}/remove/", {"confirm_name": "Restaurant a"}),
        browser.post(f"{base}/exports/"),
        browser.get(f"{base}/exports/{a.id}/download/"),
        browser.post("/auth/ownership/confirm/", {"token": "x"}),
        browser.post("/auth/ownership/accept/", {"token": "x"}),
    ]


def test_signing_in_is_not_enough(a, owner):
    before = snapshot(a)
    assert {error(r) for r in sensitive(a, owner)} == {REQUIRED}
    head = owner.client.head(f"/api/v1/restaurants/{a.id}/exports/{a.id}/download/")
    assert head.status_code == 403
    assert snapshot(a) == before
    # Being asked for the password is not a refused attempt.
    assert not AuditLog.objects.filter(action="access.denied").exists()


def test_confirming_opens_them_for_five_minutes(a, owner):
    old_id = owner.session_id()
    assert confirm(owner).status_code == 204
    assert owner.session_id() != old_id
    assert REQUIRED not in {error(r) for r in sensitive(a, owner) if r.status_code >= 400}

    session = owner.client.session
    for stamp in (time.time() - 301, time.time() + 1000, 0):
        session["password_confirmed_at"] = stamp
        session.save()
        assert {error(r) for r in sensitive(a, owner)} == {REQUIRED}


def test_it_belongs_to_one_session(a, owner):
    confirm(owner)
    other = Browser()
    other.login(a.owner.email)
    assert {error(r) for r in sensitive(a, other)} == {REQUIRED}


def test_guessing_is_limited_and_recorded(a, owner):
    codes = [confirm(owner, "wrong").status_code for _ in range(6)]
    assert codes == [400] * 5 + [429]
    assert confirm(owner).status_code == 429
    entries = AuditLog.objects.filter(action="auth.confirmation_failed")
    assert entries.count() == 5
    assert {e.actor_id for e in entries} == {a.owner.id}
    RateLimit.objects.all().delete()
    assert confirm(owner).status_code == 204


def test_visitors_cannot_confirm(db):
    assert confirm(Browser()).status_code == 401


def test_platform_recovery_needs_it_too(a):
    from .test_platform_staff import make_staff

    boss = sign_in(make_staff("boss", "owner").user)
    path = f"/platform/restaurants/{a.id}/recoveries/"
    assert error(boss.post(path, {})) == REQUIRED
    assert error(with_recent_password(boss).post(path, {})) == "invalid"


def test_password_reset_ends_it(a, owner):
    confirm(owner)
    a.owner.refresh_from_db()
    a.owner.set_password("another long secret")
    a.owner.save()
    assert {r.status_code for r in sensitive(a, owner)} == {401}


def test_people_without_a_password_cannot_confirm(db):
    assert confirm(sign_in(make_user("x")), "").status_code == 400
