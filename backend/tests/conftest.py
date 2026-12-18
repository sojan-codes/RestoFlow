import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.backends.base.operations import BaseDatabaseOperations
from django.test import Client
from django_tasks_db.management.commands.db_worker import Worker

from apps.access.models import BranchAssignment, Membership, Role
from apps.access.services import create_restaurant
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch

PASSWORD = "correct horse battery"


def pytest_configure():
    """Tests delete stored files and more, so they must never use the development settings."""
    backend = settings.STORAGES["private"]["BACKEND"]
    if backend != "django.core.files.storage.InMemoryStorage":
        pytest.exit("Refusing to run: these are not the test settings.", returncode=3)


@pytest.fixture(scope="session", autouse=True)
def allow_emptying_the_audit_log_between_tests():
    """Some tests really commit, and Django then empties every table.

    The audit log refuses that, so the refusal is switched off for that one step. Only the
    owner of the table can do this, which the app is not in production.
    """
    original = BaseDatabaseOperations.execute_sql_flush

    def flush(self, statements):
        alter = "ALTER TABLE audit_auditlog {} TRIGGER append_only"
        original(self, [alter.format("DISABLE"), *statements, alter.format("ENABLE")])

    with patch.object(BaseDatabaseOperations, "execute_sql_flush", flush):
        yield


def make_user(name, password=None, **fields):
    return get_user_model().objects.create_user(
        email=f"{name}@example.com", password=password, full_name=name, **fields
    )


def make_restaurant(key):
    """A restaurant with two branches, an owner, two managers and three kinds of employee."""
    owner = make_user(f"owner-{key}")
    restaurant = create_restaurant(
        name=f"Restaurant {key}", slug=f"restaurant-{key}", owner=owner, branch_name=f"{key} main"
    )
    result = SimpleNamespace(restaurant=restaurant, id=restaurant.id, owner=owner)
    with tenant_context(restaurant.id):
        result.main = Branch.objects.get()
        result.second = Branch.objects.create(restaurant=restaurant, name=f"{key} second")
        result.roles = {role.name: role for role in Role.objects.all()}
        for role, branches in {
            "waiter": [result.main],  # One branch only.
            "floater": [None],  # Every branch.
            "unassigned": [],  # A member, but of no branch.
            "manager": [result.main],
            "head_manager": [None],
        }.items():
            held = result.roles["Manager" if "manager" in role else "Waiter"]
            user = make_user(f"{role}-{key}")
            membership = Membership.objects.create(restaurant=restaurant, user=user)
            for branch in branches:
                BranchAssignment.objects.create(
                    restaurant=restaurant, membership=membership, branch=branch, role=held
                )
            setattr(result, role, user)
            setattr(result, f"{role}_membership", membership)
    return result


@pytest.fixture
def a(db):
    return make_restaurant("a")


@pytest.fixture
def b(db):
    return make_restaurant("b")


def database_setting():
    """The restaurant PostgreSQL itself believes is current, or '' for none."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT COALESCE(current_setting('app.restaurant_id', true), '')")
        return cursor.fetchone()[0]


class Browser:
    """Uses the API the way a real browser does, with CSRF checks switched on."""

    def __init__(self, **environ):
        self.client = Client(enforce_csrf_checks=True, **environ)

    def csrf(self):
        return self.client.get("/api/v1/auth/csrf/").json()["csrf_token"]

    def get(self, path):
        return self.client.get(f"/api/v1{path}")

    def put(self, path, data):
        return self.post(path, data, method="put")

    def post(self, path, data=None, token=None, headers=None, method="post"):
        token = self.csrf() if token is None else token
        return getattr(self.client, method)(
            f"/api/v1{path}",
            data if data is not None else {},
            content_type="application/json",
            headers={"X-CSRFToken": token, **(headers or {})},
        )

    def login(self, email, password=PASSWORD):
        return self.post("/auth/login/", {"email": email, "password": password})

    def session_id(self):
        return self.client.cookies[settings.SESSION_COOKIE_NAME].value


def run_jobs():
    """Run every job that is due, with the real worker."""
    worker = Worker(
        queue_names=["default"],
        excluded_queue_names=[],
        interval=0,
        batch=True,
        backend_name="default",
        startup_delay=False,
        max_tasks=None,
        worker_id="test",
    )
    # The worker drops its connection between jobs, which would end the test's transaction.
    with patch("django_tasks_db.management.commands.db_worker.close_old_connections"):
        worker.run()


def sign_in(user):
    """A browser already signed in, for tests that are not about signing in."""
    browser = Browser()
    browser.client.force_login(user)
    return browser


def with_recent_password(browser):
    """As if the password had just been confirmed. tests/test_reauth.py tests the real thing."""
    session = browser.client.session
    session["password_confirmed_at"] = time.time()
    session.save()
    return browser
