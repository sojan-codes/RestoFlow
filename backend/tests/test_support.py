"""Support tickets, and the limits of what platform staff can see in a restaurant."""

from datetime import timedelta

import pytest
from django.core import mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.access.api import MEMBER_OR_SUPPORT
from apps.audit.models import AuditLog
from apps.notifications.models import Notification
from apps.support.models import AccessGrant, SupportTicket
from apps.tenancy.context import platform_context, tenant_context

from .conftest import make_user, run_jobs, sign_in, with_recent_password
from .test_every_endpoint import call, endpoints
from .test_orders import Staff, set_up
from .test_platform_staff import make_staff
from .test_restaurant_access import code


@pytest.fixture
def shop(a):
    return set_up(a)


@pytest.fixture
def owner(shop):
    staff = Staff(shop.owner, shop)
    with_recent_password(staff.browser)
    return staff


@pytest.fixture
def agent(db):
    return make_staff("agent", "support", ["platform.support.handle"])


@pytest.fixture
def desk(agent):
    return sign_in(agent.user)


@pytest.fixture
def ticket(owner):
    data = {"subject": "Orders look wrong", "body": "Please help"}
    return owner.post("support/", data).json()["ticket"]


def path_of(shop, ticket):
    return f"/platform/support/{shop.id}/{ticket['id']}/"


WISH = {"areas": ["orders"], "hours": 4, "reason": "To look at order 12"}


def ask(desk, shop, ticket, **changes):
    answer = desk.post(f"{path_of(shop, ticket)}access/", WISH | changes)
    assert answer.status_code == 201, answer.content
    return answer.json()["grants"][0]


def let_in(desk, owner, shop, ticket, **changes):
    grant = ask(desk, shop, ticket, **changes)
    answer = owner.post(f"support-access/{grant['id']}/approve/")
    assert answer.json()["is_active"] is True
    return grant


def orders(shop):
    return f"/restaurants/{shop.id}/branches/{shop.main.id}/orders/"


class TestTickets:
    def test_full_path(self, shop, owner, desk, ticket):
        [row] = desk.get("/platform/support/?status=open").json()["results"]
        assert (row["restaurant"], row["subject"]) == ("Restaurant a", "Orders look wrong")
        desk.post(f"{path_of(shop, ticket)}reply/", {"body": "Which order?"})
        found = owner.get(f"support/{ticket['id']}/").json()
        assert found["ticket"]["status"] == "answered"
        assert [m["from_platform"] for m in found["messages"]] == [False, True]
        with tenant_context(shop.id):
            assert Notification.objects.filter(type="support.answered").count() == 1
        owner.post(f"support/{ticket['id']}/reply/", {"body": "Number 12"})
        owner.post(f"support/{ticket['id']}/close/")
        assert desk.get("/platform/support/?status=open").json()["results"] == []

    def test_tickets_stay_with_their_restaurant(self, shop, b, ticket):
        other = Staff(b.owner, b)
        assert other.get("support/").json()["results"] == []
        assert other.get(f"support/{ticket['id']}/").status_code == 404

    def test_employees_without_the_permission(self, shop, ticket):
        assert Staff(shop.waiter, shop).get("support/").status_code == 403
        assert Staff(shop.head_manager, shop).get("support/").status_code == 200

    def test_the_platform_opens_one_for_a_caller(self, shop, owner, desk):
        data = {"restaurant_id": str(shop.id), "subject": "Call", "body": "As discussed"}
        assert desk.post("/platform/support/", data).status_code == 201
        assert owner.get("support/").json()["results"][0]["subject"] == "Call"
        missing = data | {"restaurant_id": str(shop.main.id)}
        assert desk.post("/platform/support/", missing).status_code == 404

    def test_the_database_shows_the_list_to_platform_staff_only(self, shop, agent, ticket):
        def visible(user):
            with platform_context(user.pk):
                return SupportTicket._base_manager.count()

        assert visible(agent.user) == 1
        assert visible(make_user("nobody")) == visible(shop.owner) == 0
        agent.is_active = False
        agent.save()
        assert visible(agent.user) == 0
        with platform_context(agent.user.pk), transaction.atomic():
            assert AccessGrant._base_manager.count() == 0  # No other table opens.


class TestAccess:
    def test_nothing_without_a_grant(self, shop, desk, ticket):
        assert desk.get(orders(shop)).status_code == 404
        ask(desk, shop, ticket)
        assert desk.get(orders(shop)).status_code == 404  # Asking is not enough.

    def test_full_path(self, shop, owner, desk, ticket):
        grant = let_in(desk, owner, shop, ticket)
        assert desk.get(orders(shop)).status_code == 200
        assert desk.get(orders(shop)).status_code == 200
        with tenant_context(shop.id):
            seen = AuditLog.objects.filter(action="support.access_used")
            assert seen.count() == 1  # Once an hour for each page.
            actions = set(AuditLog.objects.values_list("action", flat=True))
        assert {"support.access_requested", "support.access_granted"} <= actions

        owner.post(f"support-access/{grant['id']}/end/")
        assert desk.get(orders(shop)).status_code == 404

    def test_only_the_areas_that_were_allowed(self, shop, owner, desk, ticket):
        let_in(desk, owner, shop, ticket)
        here = f"/restaurants/{shop.id}/branches/{shop.main.id}"
        assert desk.get(f"{here}/stock/").status_code == 403
        assert desk.get(f"/restaurants/{shop.id}/members/").status_code == 403
        access = desk.get(f"/restaurants/{shop.id}/access/").json()
        assert access["everywhere"] == ["kitchen.view", "order.view", "table.view"]
        assert access["is_owner"] is False

    def test_every_endpoint_with_every_area(self, shop, owner, desk, ticket):
        """Looking works where it was allowed. Changing anything never does."""
        let_in(desk, owner, shop, ticket, areas=[str(a) for a in AccessGrant.Area])
        opened = frozenset().union(*AccessGrant.OPENS.values())
        assert all(permission.endswith(".view") for permission in opened)
        token = desk.csrf()
        looked = 0
        for method, path, view, needed in endpoints(shop):
            status = call(desk, method, path, token, view).status_code
            if method != "GET":
                assert status == 404, (method, path)
            elif needed == MEMBER_OR_SUPPORT or needed in opened:
                assert status in (200, 400, 404), (method, path, status)
                looked += status == 200
            else:
                assert status == 403, (method, path, status)
        assert looked > 10

    def test_it_ends_by_itself(self, shop, owner, desk, ticket):
        let_in(desk, owner, shop, ticket)
        with tenant_context(shop.id):
            AccessGrant.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        assert desk.get(orders(shop)).status_code == 404

    def test_it_ends_with_the_job(self, shop, owner, desk, agent, ticket):
        let_in(desk, owner, shop, ticket)
        agent.granted_permissions.all().delete()
        assert desk.get(orders(shop)).status_code == 404

    def test_it_is_for_one_person_and_one_restaurant(self, shop, b, owner, desk, ticket):
        let_in(desk, owner, shop, ticket)
        other = make_staff("other", "support", ["platform.support.handle"])
        assert sign_in(other.user).get(orders(shop)).status_code == 404
        assert desk.get(f"/restaurants/{b.id}/access/").status_code == 404

    def test_only_an_owner_with_their_password_decides(self, shop, desk, ticket):
        grant = ask(desk, shop, ticket)
        path = f"support-access/{grant['id']}/approve/"
        assert Staff(shop.head_manager, shop).post(path).status_code == 403
        assert code(Staff(shop.owner, shop).post(path)) == "password_confirmation_required"

    def test_refusing_is_final(self, shop, owner, desk, ticket):
        grant = ask(desk, shop, ticket)
        assert code(desk.post(f"{path_of(shop, ticket)}access/", WISH)) == "already_asked"
        owner.post(f"support-access/{grant['id']}/refuse/")
        assert code(owner.post(f"support-access/{grant['id']}/approve/")) == "wrong_status"
        assert desk.get(orders(shop)).status_code == 404

    @pytest.mark.parametrize("changes", [{"hours": 73}, {"areas": []}, {"areas": ["money"]}])
    def test_limits(self, shop, desk, ticket, changes):
        answer = desk.post(f"{path_of(shop, ticket)}access/", WISH | changes)
        assert answer.status_code == 400

    def test_the_database_refuses_access_nobody_allowed(self, shop, agent, ticket):
        with tenant_context(shop.id), pytest.raises(IntegrityError), transaction.atomic():
            AccessGrant.objects.create(
                restaurant=shop.restaurant,
                ticket_id=ticket["id"],
                staff=agent,
                areas=["orders"],
                hours=1,
                reason="x",
                status="active",
                expires_at=timezone.now() + timedelta(hours=1),
            )


class TestIssuedByThePlatformOwner:
    def test_works_and_every_owner_hears_of_it(self, shop, owner, desk, agent, ticket):
        chief = with_recent_password(sign_in(make_staff("chief", "owner").user))
        path = f"{path_of(shop, ticket)}access/issue/"
        data = WISH | {"staff_id": str(agent.id)}
        assert chief.post(path, data).status_code == 201
        assert desk.get(orders(shop)).status_code == 200
        run_jobs()
        assert mail.outbox[-1].to == [shop.owner.email]
        assert "To look at order 12" in mail.outbox[-1].body
        [grant] = owner.get("support-access/").json()["results"]
        assert grant["issued_by_platform"] is True
        owner.post(f"support-access/{grant['id']}/end/")
        assert desk.get(orders(shop)).status_code == 404

    def test_nobody_else_can(self, shop, desk, agent, ticket):
        path = f"{path_of(shop, ticket)}access/issue/"
        data = WISH | {"staff_id": str(agent.id)}
        assert with_recent_password(desk).post(path, data).status_code == 403

    def test_only_for_those_who_handle_support(self, shop, ticket):
        chief = with_recent_password(sign_in(make_staff("chief", "owner").user))
        admin = make_staff("admin", "admin", ["platform.audit.view"])
        path = f"{path_of(shop, ticket)}access/issue/"
        assert chief.post(path, WISH | {"staff_id": str(admin.id)}).status_code == 400
