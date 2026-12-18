import json
import re
from datetime import timedelta
from smtplib import SMTPException

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core import mail
from django.core.management import call_command
from django.db import transaction
from django.utils import timezone
from django_tasks_db.models import DBTaskResult

from apps.accounts.tasks import send_password_reset_email
from apps.accounts.tokens import make_registration_token, make_reset_token
from apps.core.mail import RETRY_DELAYS
from apps.core.models import RateLimit

from .conftest import PASSWORD, Browser, make_user, run_jobs

User = get_user_model()
NEW_PASSWORD = "another long secret"


def token_in(message):
    link = re.search(r"http\S+#token=(\S+)", message.body)
    assert link[0].startswith("http://localhost:5173/")
    return link[1]


def error_code(response):
    return response.json()["error"]["code"]


@pytest.fixture
def user(db):
    return make_user("asha", password=PASSWORD)


class TestRegistration:
    def confirm(self, token, password=PASSWORD, full_name="Asha Rai"):
        return Browser().post(
            "/auth/register/confirm/",
            {"token": token, "password": password, "full_name": full_name},
        )

    def test_full_path_gives_an_account_without_any_access(self, a):
        assert Browser().post("/auth/register/", {"email": "New@Example.com"}).status_code == 202
        assert not User.objects.filter(email="new@example.com").exists()
        run_jobs()
        [message] = mail.outbox
        assert message.to == ["new@example.com"]

        response = self.confirm(token_in(message))
        assert response.status_code == 201
        assert response.content == b""
        browser = Browser()
        assert browser.login("new@example.com").json()["restaurants"] == []
        assert browser.get(f"/restaurants/{a.id}/").status_code == 404

    def test_answer_does_not_reveal_existing_accounts(self, user):
        make_user("inactive", is_active=False)
        answers = set()
        for name in ("asha", "inactive", "nobody"):
            response = Browser().post("/auth/register/", {"email": f"{name}@example.com"})
            answers.add((response.status_code, response.content))
        assert answers == {(202, b"")}
        assert DBTaskResult.objects.count() == 3  # The same work is queued for all three.
        run_jobs()
        assert {m.to[0]: m.subject for m in mail.outbox} == {
            "asha@example.com": "You already have an account",
            "nobody@example.com": "Confirm your email address",
        }

    def test_link_works_once_and_cannot_take_over_an_account(self, user):
        token = make_registration_token("new@example.com")
        assert self.confirm(token).status_code == 201
        again = self.confirm(token, password=NEW_PASSWORD)
        assert (again.status_code, error_code(again)) == (400, "invalid_link")
        existing = self.confirm(make_registration_token(user.email), password=NEW_PASSWORD)
        assert error_code(existing) == "invalid_link"
        user.refresh_from_db()
        assert user.check_password(PASSWORD)

    def test_forged_or_expired_links_are_refused(self, user, settings):
        token = make_registration_token("new@example.com")
        for bad in (token[:-2] + "xx", "junk", make_reset_token(user)):
            assert error_code(self.confirm(bad)) == "invalid_link"
        settings.REGISTRATION_TIMEOUT = -1
        assert error_code(self.confirm(token)) == "invalid_link"
        assert User.objects.count() == 1

    @pytest.mark.parametrize("password", ["short", "password123", "asha rai name", "x" * 129])
    def test_weak_passwords_are_refused(self, db, password):
        response = self.confirm(
            make_registration_token("new@example.com"), password, full_name="asha rai name"
        )
        assert response.status_code == 400
        assert list(response.json()["error"]["fields"]) == ["password"]
        assert not User.objects.exists()


class TestPasswordReset:
    def confirm(self, token, password=NEW_PASSWORD):
        return Browser().post(
            "/auth/password-reset/confirm/", {"token": token, "password": password}
        )

    def test_full_path(self, user):
        signed_in = [Browser(), Browser()]
        for browser in signed_in:
            browser.login(user.email)
        assert Browser().post("/auth/password-reset/", {"email": user.email}).status_code == 202
        run_jobs()
        token = token_in(mail.outbox[0])

        response = self.confirm(token)
        assert (response.status_code, response.content) == (204, b"")
        # Everyone is signed out, including whoever may have stolen the old password.
        assert [b.get("/auth/me/").status_code for b in signed_in] == [401, 401]
        assert Browser().login(user.email, PASSWORD).status_code == 401
        assert Browser().login(user.email, NEW_PASSWORD).status_code == 200
        assert error_code(self.confirm(token, "a third long secret")) == "invalid_link"

        run_jobs()
        assert mail.outbox[-1].subject == "Your password was changed"
        assert "token" not in mail.outbox[-1].body

    def test_answer_does_not_reveal_existing_accounts(self, user):
        make_user("inactive", is_active=False)
        answers = set()
        for name in ("asha", "inactive", "nobody"):
            response = Browser().post("/auth/password-reset/", {"email": f"{name}@example.com"})
            answers.add((response.status_code, response.content))
        assert answers == {(202, b"")}
        assert DBTaskResult.objects.count() == 3
        run_jobs()
        assert [m.to for m in mail.outbox] == [["asha@example.com"]]

    def test_bad_links_are_refused(self, user, settings):
        other = make_user("other", password=PASSWORD)
        token = make_reset_token(user)
        uid, secret = token.split(".")
        swapped = f"{make_reset_token(other).split('.')[0]}.{secret}"
        registration = make_registration_token(user.email)
        for bad in (swapped, uid, f"{uid}.", ".", "é.é", "junk", registration, token + "x"):
            assert error_code(self.confirm(bad)) == "invalid_link", bad
        settings.PASSWORD_RESET_TIMEOUT = -1
        assert error_code(self.confirm(token)) == "invalid_link"

    def test_link_stops_working_after_signing_in_or_deactivation(self, user):
        token = make_reset_token(user)
        Browser().login(user.email)
        assert error_code(self.confirm(token)) == "invalid_link"
        user.refresh_from_db()
        token = make_reset_token(user)
        User.objects.update(is_active=False)
        assert error_code(self.confirm(token)) == "invalid_link"

    def test_weak_password_is_refused_and_link_still_works(self, user):
        token = make_reset_token(user)
        assert self.confirm(token, "short").json()["error"]["fields"]["password"]
        assert self.confirm(token).status_code == 204

    def test_reset_ends_a_login_block(self, user):
        browser = Browser()
        for _ in range(11):
            browser.login(user.email, "wrong")
        self.confirm(make_reset_token(user))
        assert browser.login(user.email, NEW_PASSWORD).status_code == 200


@pytest.mark.parametrize("path", ["/auth/register/", "/auth/password-reset/"])
class TestEmailLimits:
    def test_one_person_cannot_be_flooded(self, user, path):
        for email in (user.email, "nobody@example.com"):  # Same for both, so nothing leaks.
            codes = [Browser().post(path, {"email": email}).status_code for _ in range(4)]
            assert codes == [202, 202, 202, 429]

    def test_one_address_cannot_send_to_many(self, db, path):
        codes = [
            Browser().post(path, {"email": f"user{i}@example.com"}).status_code for i in range(21)
        ]
        assert codes == [202] * 20 + [429]


class TestJobs:
    def test_stored_jobs_never_contain_the_token(self, user):
        Browser().post("/auth/password-reset/", {"email": user.email})
        run_jobs()
        token = token_in(mail.outbox[0])
        [job] = DBTaskResult.objects.all()
        assert job.status == "SUCCESSFUL"
        assert job.args_kwargs == {"args": [], "kwargs": {"email": user.email}}
        assert token not in json.dumps([job.return_value, job.traceback])

    def test_undone_transaction_queues_nothing(self, user):
        with pytest.raises(RuntimeError), transaction.atomic():
            send_password_reset_email.enqueue(email=user.email)
            raise RuntimeError
        assert not DBTaskResult.objects.exists()

    def test_failed_email_is_retried_then_given_up(self, user, monkeypatch):
        def fail(*args, **kwargs):
            raise SMTPException("server is down")

        monkeypatch.setattr("apps.core.mail.send_mail", fail)
        send_password_reset_email.enqueue(email=user.email)
        for attempt, delay in enumerate(RETRY_DELAYS, start=1):
            run_jobs()
            job = DBTaskResult.objects.get(status="READY")
            assert job.args_kwargs["kwargs"] == {"email": user.email, "attempt": attempt}
            assert abs(job.run_after - timezone.now() - delay) < timedelta(seconds=10)
            run_jobs()  # Not due yet, so nothing happens.
            assert DBTaskResult.objects.filter(status="READY").count() == 1
            DBTaskResult.objects.filter(id=job.id).update(run_after=timezone.now())
        run_jobs()
        assert not DBTaskResult.objects.filter(status="READY").exists()
        assert DBTaskResult.objects.filter(status="FAILED").count() == 1

    def test_retry_succeeds_once_the_server_is_back(self, user, monkeypatch):
        with monkeypatch.context() as broken:
            broken.setattr("apps.core.mail.send_mail", lambda *a: (_ for _ in ()).throw(OSError()))
            send_password_reset_email.enqueue(email=user.email)
            run_jobs()
        assert mail.outbox == []
        DBTaskResult.objects.filter(status="READY").update(run_after=timezone.now())
        run_jobs()
        assert len(mail.outbox) == 1


def test_housekeeping_deletes_only_what_is_over(user):
    old = timezone.now() - timedelta(days=2)
    keep, expired = Browser(), Browser()
    for browser in (keep, expired):
        browser.login(user.email)
    Session.objects.filter(session_key=expired.session_id()).update(expire_date=old)
    RateLimit.objects.create(key="old", count=1, resets_at=old)
    RateLimit.objects.create(key="new", count=1, resets_at=timezone.now() + timedelta(hours=1))
    for _ in range(2):
        send_password_reset_email.enqueue(email=user.email)
    run_jobs()
    done = DBTaskResult.objects.first()
    DBTaskResult.objects.filter(id=done.id).update(finished_at=old)

    call_command("housekeeping", verbosity=0)
    assert [s.session_key for s in Session.objects.all()] == [keep.session_id()]
    keys = set(RateLimit.objects.values_list("key", flat=True))
    assert "new" in keys and "old" not in keys
    assert DBTaskResult.objects.count() == 1
    assert settings.SESSION_ENGINE == "django.contrib.sessions.backends.db"
