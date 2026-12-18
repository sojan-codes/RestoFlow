import pytest
from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError

User = get_user_model()
pytestmark = pytest.mark.django_db
PASSWORD = "correct horse battery"


def make_user(email="Asha@Example.com"):
    return User.objects.create_user(email=email, password=PASSWORD, full_name="Asha")


def test_password_is_stored_as_argon2_hash():
    user = make_user()
    assert user.password.startswith("argon2")
    assert PASSWORD not in user.password


def test_login_ignores_email_case():
    user = make_user()
    assert user.email == "asha@example.com"
    assert authenticate(username="ASHA@example.COM", password=PASSWORD) == user
    assert authenticate(username="asha@example.com", password="wrong") is None


def test_inactive_user_cannot_log_in():
    user = make_user()
    user.is_active = False
    user.save()
    assert authenticate(username=user.email, password=PASSWORD) is None


def test_same_email_in_other_case_is_rejected():
    make_user()
    with pytest.raises(IntegrityError):
        make_user("ASHA@EXAMPLE.COM")


def test_database_rejects_mixed_case_written_past_save():
    with pytest.raises(IntegrityError):
        User.objects.bulk_create([User(email="Mixed@Example.com", full_name="M")])
