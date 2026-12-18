import io
import json
import zipfile
from datetime import timedelta

import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.utils import timezone
from django_tasks_db.models import DBTaskResult

from apps.access.models import Membership
from apps.access.permissions import Permission
from apps.audit.models import AuditLog
from apps.exports import content, services
from apps.exports.models import DataExport
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .conftest import sign_in, with_recent_password
from .test_ownership import Owner, add_owner, mails
from .test_platform_staff import make_staff
from .test_restaurant_access import Actor, code, make_member, make_role, override
from .test_tenant_schema import tenant_tables


@pytest.fixture(autouse=True)
def empty_storage(db):
    yield
    for name in stored_files():
        services.storage().delete(name)


def stored_files():
    try:
        return [f"exports/{n}" for n in services.storage().listdir("exports")[1]]
    except FileNotFoundError:
        return []


@pytest.fixture
def owner(a):
    return Owner(a.owner, a)


def ready(owner):
    """Ask for an export, let the job make it, and return its ID."""
    response = owner.post("exports/")
    assert response.status_code == 202
    mails()
    return response.json()["id"]


def download(actor, export_id):
    return actor.get(f"exports/{export_id}/download/")


def unpack(response):
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        return {n.removesuffix(".json"): json.loads(archive.read(n)) for n in archive.namelist()}


def export_actions(tenant):
    with tenant_context(tenant.id):
        entries = AuditLog.objects.filter(action__startswith="export.").order_by("id")
        return [(e.action.removeprefix("export."), e.source, e.actor_id) for e in entries]


def row(tenant):
    with tenant_context(tenant.id):
        return DataExport.objects.latest("id")


class TestContent:
    def test_full_path_contains_everything_of_this_restaurant_only(self, a, b, owner):
        Owner(b.owner, b).post("members/", {})  # Leaves traces in both restaurants' logs.
        override(b, b.waiter_membership, "bill.view", "deny")
        owner.post(
            "members/",
            {
                "email": "invited@example.com",
                "assignments": [{"role_id": str(a.roles["Chef"].id), "branch_id": None}],
            },
        )
        response = download(owner, ready(owner))
        assert response.status_code == 200
        assert response["Content-Type"] == "application/zip"
        assert response["Content-Disposition"].startswith('attachment; filename="restaurant-a-')
        assert "no-store" in response["Cache-Control"]

        files = unpack(response)
        assert files["restaurant"]["id"] == str(a.id)
        assert {x["name"] for x in files["branches"]} == {"a main", "a second"}
        assert {x["user__email"] for x in files["members"]} >= {a.owner.email, a.waiter.email}
        assert "invited@example.com" in {x["invited_email"] for x in files["members"]}
        assert len(files["roles"]) == 6
        assert "member.invited" in {x["action"] for x in files["audit_log"]}
        assert files["about"]["rows"]["branches"] == 2

        text = json.dumps(files)
        foreign = [str(b.id), "b main", "Restaurant b", b.owner.email, b.waiter.email]
        with tenant_context(b.id):
            foreign += map(str, Membership.objects.values_list("id", flat=True))
        assert not [x for x in foreign if x in text]

    def test_no_secrets(self, a, owner):
        a.owner.set_password("correct horse battery")
        a.owner.save()
        owner = Owner(a.owner, a)
        export_id = ready(owner)
        key, name = row(a).file_key, row(a).file_name
        text = json.dumps(unpack(download(owner, export_id)))
        for secret in (key, name, a.owner.password, "argon2", "file_key"):
            assert secret not in text

    def test_every_tenant_table_was_considered(self, db):
        """A new table must be exported, or listed with the reason why not."""
        exported = {model._meta.db_table for model, _ in content.EXPORTED.values()}
        assert exported.isdisjoint(content.NOT_EXPORTED)
        assert exported | set(content.NOT_EXPORTED) == set(tenant_tables())

    def test_a_foreign_row_stops_the_export(self, a, b, monkeypatch):
        """Simulates the filter and PostgreSQL both failing."""
        monkeypatch.setattr(content, "current_restaurant_id", lambda: b.id)
        with tenant_context(a.id), pytest.raises(content.WrongRestaurantError):
            content._rows(Membership.objects.all(), ["id"])


class TestWhoMayExport:
    def attempts(self, user, a, export_id):
        actor = Owner(user, a)
        return [actor.get("exports/"), actor.post("exports/"), download(actor, export_id)]

    def test_never_managers_employees_outsiders_or_platform_staff(self, a, b, owner):
        export_id = ready(owner)
        strongest = make_member(a, "x", (make_role(a, "Max", Permission, "manager"), None))
        override(a, strongest, Permission.DATA_EXPORT, "allow", by_owner=True)
        for user in (a.waiter, a.manager, a.head_manager, strongest.user):
            assert {r.status_code for r in self.attempts(user, a, export_id)} == {403}
        for user in (b.owner, make_staff("boss", "owner").user):
            assert {r.status_code for r in self.attempts(user, a, export_id)} == {404}
        assert download(Owner(b.owner, b), export_id).status_code == 404

    def test_each_owner_only_their_own(self, a, owner):
        export_id = ready(owner)
        partner = Owner(add_owner(a, "partner"), a)
        assert download(partner, export_id).status_code == 404
        assert partner.get("exports/").json()["results"] == []

    def test_suspended_restaurant(self, a, owner):
        with tenant_context(a.id):
            Restaurant.objects.filter(id=a.id).update(status="suspended")
        assert download(owner, ready(owner)).status_code == 200
        assert owner.get("access/").status_code == 403  # Nothing else opens up.
        assert Owner(a.head_manager, a).post("exports/").status_code == 403

    def test_ownership_lost_before_the_job_runs(self, a, owner):
        add_owner(a, "partner")
        owner.post("exports/")
        with tenant_context(a.id):
            Membership.objects.filter(user=a.owner).update(status="removed", is_owner=False)
        assert mails() == {}
        assert row(a).status == "failed"
        assert stored_files() == []
        assert export_actions(a)[-1] == ("failed", "job", a.owner.id)

    def test_deactivated_before_the_job_runs(self, a, owner):
        owner.post("exports/")
        a.owner.is_active = False
        a.owner.save()
        mails()
        assert row(a).status == "failed"

    def test_ownership_lost_before_the_download(self, a, owner):
        export_id = ready(owner)
        with tenant_context(a.id):
            Membership.objects.filter(user=a.owner).update(is_owner=False)
        assert download(owner, export_id).status_code == 403
        with tenant_context(a.id):
            Membership.objects.filter(user=a.owner).update(status="removed")
        assert download(owner, export_id).status_code == 404


class TestProtection:
    def test_the_file_alone_is_useless(self, a, owner):
        ready(owner)
        [name] = stored_files()
        assert len(name) > 40
        stored = services.storage().open(name).read()
        assert not zipfile.is_zipfile(io.BytesIO(stored))
        assert b"Restaurant a" not in stored

    def test_the_api_never_shows_where_it_is(self, a, owner):
        ready(owner)
        [listed] = owner.get("exports/").json()["results"]
        assert set(listed) == {"id", "status", "size", "sha256", "created_at", "expires_at"}
        assert listed["status"] == "ready"

    def test_expires_after_a_day(self, a, owner):
        export_id = ready(owner)
        left = row(a).expires_at - timezone.now()
        assert timedelta(hours=23, minutes=59) < left <= timedelta(hours=24)
        with tenant_context(a.id):
            DataExport.objects.update(expires_at=timezone.now())
        response = download(owner, export_id)
        assert (response.status_code, code(response)) == (410, "export_expired")

    def test_file_and_key_are_destroyed(self, a, owner):
        export_id = ready(owner)
        services.expire(a.id, export_id)  # Too early: nothing happens.
        assert len(stored_files()) == 1
        with tenant_context(a.id):
            DataExport.objects.update(expires_at=timezone.now())
        DBTaskResult.objects.filter(status="READY").update(run_after=timezone.now())
        mails()
        export = row(a)
        assert (export.status, export.file_key, export.file_name) == ("expired", "", "")
        assert stored_files() == []
        assert download(owner, export_id).status_code == 410
        assert export_actions(a)[-1] == ("deleted", "job", None)

    def test_housekeeping_removes_forgotten_files(self, a, owner, monkeypatch):
        ready(owner)
        [current] = stored_files()
        services.storage().save("exports/forgotten", ContentFile(b"x"))
        original = services.storage().get_created_time
        old = timezone.now() - timedelta(days=3)
        monkeypatch.setattr(
            services.storage(),
            "get_created_time",
            lambda name: old if name.endswith("forgotten") else original(name),
            raising=False,
        )
        call_command("housekeeping", verbosity=0)
        assert stored_files() == [current]

    def test_damaged_file_is_not_delivered(self, a, owner):
        export_id = ready(owner)
        [name] = stored_files()
        services.storage().delete(name)
        services.storage().save(name, ContentFile(b"something else"))
        owner.browser.client.raise_request_exception = False
        assert download(owner, export_id).status_code == 500
        services.storage().delete(name)
        assert download(owner, export_id).status_code == 410

    def test_the_database_keeps_no_key_without_a_file(self, a, owner):
        ready(owner)
        with (
            tenant_context(a.id),
            pytest.raises(IntegrityError, match="key_only_while_ready"),
            transaction.atomic(),
        ):
            DataExport.objects.update(status="expired")


class TestRequests:
    def test_one_at_a_time_unless_the_job_was_lost(self, a, owner):
        assert owner.post("exports/").status_code == 202
        assert code(owner.post("exports/")) == "export_running"
        with tenant_context(a.id):
            DataExport.objects.update(created_at=timezone.now() - timedelta(hours=2))
        assert owner.post("exports/").status_code == 202
        mails()
        with tenant_context(a.id):
            assert sorted(DataExport.objects.values_list("status", flat=True)) == [
                "failed",
                "ready",
            ]

    def test_daily_limit(self, owner):
        codes = []
        for _ in range(6):
            codes.append(owner.post("exports/").status_code)
            mails()
        assert codes == [202] * 5 + [429]

    def test_a_failure_leaves_nothing_behind(self, a, owner, monkeypatch):
        def broken():
            raise RuntimeError

        monkeypatch.setattr(services, "build_archive", broken)
        owner.post("exports/")
        assert mails() == {}
        assert row(a).status == "failed"
        assert stored_files() == []
        assert export_actions(a)[-1] == ("failed", "job", None)

    def test_a_failure_after_saving_deletes_the_file_too(self, a, owner, monkeypatch):
        class Broken:
            def enqueue(self, **kwargs):
                assert len(stored_files()) == 1
                raise RuntimeError

        monkeypatch.setattr(services, "send_owner_notice", Broken())
        owner.post("exports/")
        mails()
        assert row(a).status == "failed"
        assert stored_files() == []

    def test_everything_is_recorded(self, a, owner):
        export_id = ready(owner)
        download(owner, export_id)
        download(owner, export_id)
        me = a.owner.id
        assert export_actions(a) == [
            ("requested", "api", me),
            ("generated", "job", me),
            ("downloaded", "api", me),
            ("downloaded", "api", me),
        ]
        platform = with_recent_password(sign_in(make_staff("boss", "owner").user))
        seen = platform.get("/platform/audit-log/").json()["results"]
        assert not [e for e in seen if e["action"].startswith("export.")]
        assert [e["actor"] for e in Actor(a.owner, a).get("audit-log/").json()["results"]][0]

    def test_the_owner_is_told_without_a_link_to_the_file(self, a, owner):
        owner.post("exports/")
        [(subject, body)] = mails()[a.owner.email]
        assert subject == "Your data export is ready"
        assert "token" not in body and str(row(a).id) not in body
