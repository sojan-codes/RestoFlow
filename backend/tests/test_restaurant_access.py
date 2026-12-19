"""Roles and permissions inside a restaurant, and every way to get more than one's due."""

import re
import threading
import time
import uuid

import pytest
from django.core import mail
from django.db import connection, transaction
from django_tasks_db.models import DBTaskResult

from apps.access import views
from apps.access.invitations import make_invitation_token
from apps.access.models import (
    BranchAssignment,
    Membership,
    PermissionOverride,
    Role,
    RolePermission,
)
from apps.access.permissions import (
    ALLOWED_IN,
    DEFAULT_EMPLOYEE_ROLES,
    MANAGER_ONLY,
    OWNER_ONLY,
    Permission,
)
from apps.access.resolver import EVERYWHERE, load_access
from apps.audit.models import AuditLog
from apps.core.models import RateLimit
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .conftest import PASSWORD, Browser, make_user, run_jobs, sign_in

P = Permission


def make_role(tenant, name, permissions, tier="employee", may_give=()):
    with tenant_context(tenant.id):
        role = Role.objects.create(restaurant=tenant.restaurant, name=name, tier=tier)
        for permission in permissions:
            RolePermission.objects.create(
                restaurant=tenant.restaurant,
                role=role,
                permission=permission,
                can_delegate=permission in may_give,
            )
    return role


def make_member(tenant, name, *held):
    """Each item of `held` is a (role, branch) pair."""
    user = make_user(name)
    with tenant_context(tenant.id):
        member = Membership.objects.create(restaurant=tenant.restaurant, user=user)
        for role, branch in held:
            assign(tenant, member, role, branch)
    return member


def assign(tenant, member, role, branch):
    with tenant_context(tenant.id):
        return BranchAssignment.objects.create(
            restaurant=tenant.restaurant, membership=member, role=role, branch=branch
        )


def override(tenant, member, permission, effect, branch=None, by_owner=False):
    with tenant_context(tenant.id):
        return PermissionOverride.objects.create(
            restaurant=tenant.restaurant,
            membership=member,
            permission=permission,
            effect=effect,
            branch=branch,
            set_by_owner=by_owner,
        )


def access_of(tenant, member):
    with tenant_context(tenant.id):
        return load_access(Membership.objects.get(id=member.id))


def snapshot(tenant):
    """Everything that decides who may do what, to show that a refusal changed nothing."""
    with tenant_context(tenant.id):
        return (
            sorted(Membership.objects.values_list("id", "status", "is_owner")),
            sorted(map(str, BranchAssignment.objects.values_list("membership", "role", "branch"))),
            sorted(map(str, PermissionOverride.objects.values_list("membership", "effect"))),
            sorted(Role.objects.values_list("id", "name")),
            sorted(RolePermission.objects.values_list("role", "permission", "can_delegate")),
        )


def code(response):
    return response.json()["error"]["code"]


class Actor:
    """Someone using the access endpoints of one restaurant."""

    def __init__(self, user, tenant):
        self.browser, self.tenant = sign_in(user), tenant
        self.base = f"/restaurants/{tenant.id}"

    def get(self, path):
        return self.browser.get(f"{self.base}/{path}")

    def post(self, path, data=None):
        return self.browser.post(f"{self.base}/{path}", data)

    def put(self, path, data):
        return self.browser.put(f"{self.base}/{path}", data)

    def add_role(self, member, role, branch):
        data = {"role_id": str(role.id), "branch_id": str(branch.id) if branch else None}
        return self.post(f"members/{member.id}/roles/", data)

    def invite(self, email, role, branch):
        item = {"role_id": str(role.id), "branch_id": str(branch.id) if branch else None}
        return self.post("members/", {"email": email, "assignments": [item]})

    def set_override(self, member, permission, effect, branch):
        return self.post(
            f"members/{member.id}/overrides/",
            {
                "permission": permission,
                "effect": effect,
                "branch_id": str(branch.id) if branch else None,
            },
        )

    def every_change_to(self, member):
        """All the ways to change one member's access."""
        waiter, main = self.tenant.roles["Waiter"], self.tenant.main
        with tenant_context(self.tenant.id):
            held = list(member.branch_assignments.values_list("id", flat=True))
        return [
            self.post(f"members/{member.id}/suspend/"),
            self.post(f"members/{member.id}/reinstate/"),
            self.post(f"members/{member.id}/remove/"),
            self.add_role(member, waiter, main),
            self.set_override(member, "bill.view", "allow", main),
            self.set_override(member, "bill.view", "deny", main),
            *(self.post(f"members/{member.id}/roles/{i}/remove/") for i in held),
        ]


@pytest.fixture
def owner(a):
    return Actor(a.owner, a)


@pytest.fixture
def manager(a):
    """Manages the main branch only."""
    return Actor(a.manager, a)


@pytest.fixture
def head_manager(a):
    """Manages every branch, but is not an owner."""
    return Actor(a.head_manager, a)


class TestCalculation:
    def test_new_restaurant_has_the_starting_roles(self, a):
        with tenant_context(a.id):
            roles = {r.name: r for r in Role.objects.prefetch_related("permissions")}
            held = {n: {p.permission for p in r.permissions.all()} for n, r in roles.items()}
            given = [p for r in roles.values() for p in r.permissions.all() if p.can_delegate]
        assert set(roles) == {"Manager", *DEFAULT_EMPLOYEE_ROLES}
        for name, permissions in DEFAULT_EMPLOYEE_ROLES.items():
            assert (roles[name].tier, held[name]) == ("employee", permissions)
        assert roles["Manager"].tier == "manager"
        assert P.STAFF_MANAGE in held["Manager"]
        assert not held["Manager"] & (OWNER_ONLY | {P.AUDIT_VIEW, P.SALARY_MANAGE})
        assert {p.role_id for p in given} == {roles["Manager"].id}

    def test_each_branch_counts_only_its_own_roles(self, a):
        member = make_member(a, "x", (a.roles["Waiter"], a.main), (a.roles["Cashier"], a.second))
        access = access_of(a, member)
        assert access.permissions_at(a.main.id) == DEFAULT_EMPLOYEE_ROLES["Waiter"]
        assert access.permissions_at(a.second.id) == DEFAULT_EMPLOYEE_ROLES["Cashier"]
        assert access.permissions_at(EVERYWHERE) == frozenset()
        assert access.branches_with(P.PAYMENT_RECORD) == {a.second.id}
        assert access.branches_with(P.ORDER_VIEW) == {a.main.id, a.second.id}

    def test_roles_at_one_branch_add_up(self, a):
        member = make_member(a, "x", (a.roles["Waiter"], None), (a.roles["Cashier"], a.main))
        access = access_of(a, member)
        both = DEFAULT_EMPLOYEE_ROLES["Waiter"] | DEFAULT_EMPLOYEE_ROLES["Cashier"]
        assert access.permissions_at(a.main.id) == both
        assert access.permissions_at(a.second.id) == DEFAULT_EMPLOYEE_ROLES["Waiter"]
        assert access.permissions_at(EVERYWHERE) == DEFAULT_EMPLOYEE_ROLES["Waiter"]

    def test_denial_always_wins(self, a):
        member = make_member(a, "x", (a.roles["Waiter"], None))
        override(a, member, P.ORDER_VIEW, "deny")
        override(a, member, P.ORDER_VIEW, "allow", a.main)
        override(a, member, P.ORDER_CREATE, "deny", a.main)
        access = access_of(a, member)
        assert not access.has(P.ORDER_VIEW, a.main.id)
        assert not access.has(P.ORDER_VIEW, a.second.id)
        assert not access.has(P.ORDER_CREATE, a.main.id)
        assert access.has(P.ORDER_CREATE, a.second.id)
        assert not access.has(P.ORDER_CREATE, EVERYWHERE)  # Missing at one branch.
        with tenant_context(a.id):
            assert access.branches_with(P.ORDER_CREATE) == {a.second.id}

    def test_an_extra_permission_never_opens_a_branch(self, a):
        member = make_member(a, "x", (a.roles["Waiter"], a.main))
        override(a, member, P.REFUND_CREATE, "allow")
        override(a, member, P.REFUND_CREATE, "allow", a.second)
        access = access_of(a, member)
        assert access.has(P.REFUND_CREATE, a.main.id)
        assert access.permissions_at(a.second.id) == frozenset()
        assert not access.can_access_branch(a.second.id)

    def test_wrongly_stored_permissions_have_no_effect(self, a):
        everything = [*P, "made.up"]
        employee = make_member(a, "x", (make_role(a, "Odd", everything), None))
        boss = make_member(a, "y", (make_role(a, "Boss", everything, "manager"), None))
        override(a, employee, P.STAFF_MANAGE, "allow")
        override(a, boss, P.RESTAURANT_SETTINGS, "allow")
        assert access_of(a, employee).permissions_at(None) == ALLOWED_IN["employee"]
        assert access_of(a, boss).permissions_at(None) == ALLOWED_IN["manager"]

    def test_managing_at_one_branch_gives_no_power_at_another(self, a):
        member = make_member(a, "x", (a.roles["Manager"], a.main), (a.roles["Waiter"], a.second))
        override(a, member, P.STAFF_MANAGE, "allow")
        access = access_of(a, member)
        assert access.has(P.STAFF_MANAGE, a.main.id)
        assert not access.has(P.STAFF_MANAGE, a.second.id)
        assert access.may_give_at(a.second.id) == frozenset()

    def test_only_what_is_held_can_be_passed_on(self, a):
        role = make_role(a, "Lead", [P.STAFF_MANAGE, P.BILL_VIEW, P.ORDER_VIEW], "manager", P)
        member = make_member(a, "x", (role, a.main))
        assert access_of(a, member).may_give_at(a.main.id) == {P.BILL_VIEW, P.ORDER_VIEW}
        override(a, member, P.BILL_VIEW, "deny")
        override(a, member, P.REFUND_CREATE, "allow")  # Held, but not marked as passable.
        assert access_of(a, member).may_give_at(a.main.id) == {P.ORDER_VIEW}

    def test_own_access_page(self, a, manager):
        page = Actor(a.waiter, a).get("access/").json()
        assert (page["is_owner"], page["is_manager"], page["everywhere"]) == (False, False, [])
        assert page["branches"] == [
            {
                "id": str(a.main.id),
                "name": "a main",
                "timezone": "Asia/Kathmandu",
                "permissions": sorted(DEFAULT_EMPLOYEE_ROLES["Waiter"]),
            }
        ]
        assert manager.get("access/").json()["is_manager"]
        assert Actor(a.owner, a).get("access/").json()["everywhere"] == sorted(P)


class TestEndpointsNeedTheirPermission:
    def requests(self, tenant):
        member = f"members/{tenant.waiter_membership.id}"
        role = {"name": "New", "permissions": [], "may_give": []}
        item = {"role_id": str(tenant.roles["Waiter"].id), "branch_id": None}
        rule = {"permission": "bill.view", "effect": "deny", "branch_id": None}
        some = uuid.uuid7()
        return [
            (P.STAFF_VIEW, "get", "permissions/", None),
            (P.STAFF_VIEW, "get", "roles/", None),
            (P.STAFF_VIEW, "get", "members/", None),
            (P.STAFF_VIEW, "get", f"{member}/", None),
            (P.AUDIT_VIEW, "get", "audit-log/", None),
            (P.ROLE_MANAGE, "post", "roles/", {**role, "tier": "employee"}),
            (P.ROLE_MANAGE, "put", f"roles/{tenant.roles['Waiter'].id}/", role),
            (P.ROLE_MANAGE, "post", f"roles/{some}/remove/", None),
            (P.STAFF_MANAGE, "post", "members/", {"email": "n@example.com", "assignments": [item]}),
            (P.STAFF_MANAGE, "post", f"{member}/roles/", item),
            (P.STAFF_MANAGE, "post", f"{member}/roles/{some}/remove/", None),
            (P.STAFF_MANAGE, "post", f"{member}/overrides/", rule),
            (P.STAFF_MANAGE, "post", f"{member}/overrides/{some}/remove/", None),
            (P.STAFF_MANAGE, "post", f"{member}/suspend/", None),
            (P.STAFF_MANAGE, "post", f"{member}/reinstate/", None),
            (P.STAFF_MANAGE, "post", f"{member}/remove/", None),
        ]

    @pytest.mark.parametrize("needed", [P.STAFF_VIEW, P.AUDIT_VIEW, P.ROLE_MANAGE, P.STAFF_MANAGE])
    def test_holding_all_others_is_not_enough(self, a, needed):
        role = make_role(a, "Nearly", set(P) - {needed}, "manager", may_give=P)
        actor = Actor(make_member(a, "x", (role, None)).user, a)
        before, tried = snapshot(a), 0
        for permission, method, path, data in self.requests(a):
            if permission == needed:
                response = getattr(actor, method)(path, *([data] if method != "get" else []))
                assert (response.status_code, code(response)) == (403, "permission_denied"), path
                tried += 1
        assert tried
        assert snapshot(a) == before

    def test_employees_are_refused_everywhere(self, a):
        before = snapshot(a)
        for user in (a.waiter, a.floater, a.unassigned):
            for _, method, path, data in self.requests(a):
                args = [data] if method != "get" else []
                assert getattr(Actor(user, a), method)(path, *args).status_code == 403, path
        assert snapshot(a) == before

    def test_other_restaurants_and_platform_staff_get_404(self, a, b):
        from .test_platform_staff import make_staff

        before = snapshot(a)
        for user in (b.owner, b.head_manager, make_staff("boss", "owner").user):
            for _, method, path, data in self.requests(a):
                args = [data] if method != "get" else []
                assert getattr(Actor(user, a), method)(path, *args).status_code == 404, path
        assert snapshot(a) == before

    def test_restaurant_wide_pages_need_the_permission_at_every_branch(self, a):
        role = make_role(a, "Auditor", [P.AUDIT_VIEW, P.ROLE_MANAGE], "manager")
        limited = Actor(make_member(a, "x", (role, a.main)).user, a)
        full = Actor(make_member(a, "y", (role, None)).user, a)
        new = {"name": "New", "tier": "employee", "permissions": [], "may_give": []}
        for response in (limited.get("audit-log/"), limited.post("roles/", new)):
            assert (response.status_code, code(response)) == (403, "permission_denied")
        assert full.get("audit-log/").status_code == 200
        assert full.post("roles/", new).status_code == 201


class TestManagerCannotGainPower:
    def refused(self, tenant, *responses, expected="beyond_authority"):
        for response in responses:
            assert (response.status_code, code(response)) == (403, expected)

    @pytest.fixture(autouse=True)
    def nothing_changes(self, a, request):
        """Every attempt in this class must leave all access settings as they were."""
        self.a = a
        self.before = None
        yield
        assert self.before is not None, "call self.start() after preparing the test"
        assert snapshot(a) == self.before

    def start(self):
        self.before = snapshot(self.a)

    def test_cannot_change_own_access(self, a, manager, head_manager):
        self.start()
        for actor, own in [
            (manager, a.manager_membership),
            (head_manager, a.head_manager_membership),
        ]:
            self.refused(a, *actor.every_change_to(own), expected="own_access")

    def test_cannot_touch_managers_or_owners(self, a, manager, head_manager):
        with tenant_context(a.id):
            boss = Membership.objects.get(is_owner=True)
        # Also protects someone who is a manager at only one of their branches.
        mixed = make_member(a, "x", (a.roles["Waiter"], a.main), (a.roles["Manager"], a.second))
        self.start()
        for target in (a.manager_membership, mixed):
            self.refused(a, *head_manager.every_change_to(target))
        self.refused(a, *manager.every_change_to(a.head_manager_membership))
        self.refused(a, *manager.every_change_to(mixed))
        self.refused(a, *head_manager.every_change_to(boss), expected="owner_protected")

    def test_cannot_make_managers(self, a, manager, head_manager):
        # Holds nothing the manager could not give, so only its tier forbids it.
        light = make_role(a, "Light manager", [P.ORDER_VIEW], "manager")
        self.start()
        role = a.roles["Manager"]
        self.refused(
            a,
            head_manager.add_role(a.waiter_membership, light, a.main),
            head_manager.invite("friend@example.com", light, None),
        )
        self.refused(
            a,
            head_manager.add_role(a.waiter_membership, role, a.main),
            head_manager.add_role(a.waiter_membership, role, None),
            head_manager.invite("friend@example.com", role, None),
            manager.add_role(a.waiter_membership, role, a.main),
            manager.invite("friend@example.com", role, a.main),
        )

    def test_cannot_act_at_other_branches(self, a, manager):
        elsewhere = make_member(a, "x", (a.roles["Waiter"], a.second))
        self.start()
        chef = a.roles["Chef"]
        self.refused(
            a,
            manager.add_role(a.waiter_membership, chef, a.second),
            manager.add_role(a.waiter_membership, chef, None),
            manager.invite("new@example.com", chef, a.second),
            manager.invite("new@example.com", chef, None),
            manager.set_override(a.waiter_membership, "bill.view", "deny", None),
            manager.set_override(a.waiter_membership, "bill.view", "allow", a.second),
            manager.post(f"members/{elsewhere.id}/suspend/"),
            manager.post(f"members/{elsewhere.id}/remove/"),
            # Works at every branch, so one branch's manager cannot decide alone.
            manager.post(f"members/{a.floater_membership.id}/suspend/"),
            manager.post(f"members/{a.floater_membership.id}/remove/"),
            # Has no branch yet, so belongs to nobody's branch.
            manager.post(f"members/{a.unassigned_membership.id}/remove/"),
        )

    def test_one_allowed_item_does_not_carry_a_forbidden_one(self, a, manager):
        self.start()
        items = [
            {"role_id": str(a.roles["Waiter"].id), "branch_id": str(a.main.id)},
            {"role_id": str(a.roles["Waiter"].id), "branch_id": str(a.second.id)},
        ]
        data = {"email": "new@example.com", "assignments": items}
        self.refused(a, manager.post("members/", data))
        assert not DBTaskResult.objects.exists()

    def test_cannot_give_what_they_hold_but_may_not_pass_on(self, a, head_manager):
        role = make_role(a, "Refunds", [P.REFUND_CREATE])
        assert access_of(a, a.head_manager_membership).has(P.REFUND_CREATE)
        self.start()
        self.refused(
            a,
            head_manager.add_role(a.waiter_membership, role, a.main),
            head_manager.invite("friend@example.com", role, a.main),
            head_manager.set_override(a.waiter_membership, "refund.create", "allow", a.main),
        )

    def test_cannot_give_what_they_do_not_hold(self, a, head_manager):
        role = make_role(a, "Payroll", [P.ORDER_VIEW, P.SALARY_MANAGE])
        override(a, a.head_manager_membership, P.BILL_VIEW, "deny", by_owner=True)
        self.start()
        self.refused(
            a,
            head_manager.add_role(a.waiter_membership, role, a.main),
            head_manager.set_override(a.waiter_membership, "salary.manage", "allow", a.main),
            # Usually passable, but an owner has taken it away from this manager.
            head_manager.set_override(a.unassigned_membership, "bill.view", "allow", None),
            head_manager.add_role(a.unassigned_membership, a.roles["Cashier"], a.main),
        )

    def test_cannot_give_management_powers_to_employees(self, a, owner, head_manager):
        self.start()
        for permission in MANAGER_ONLY:
            for actor in (owner, head_manager):
                response = actor.set_override(a.waiter_membership, permission, "allow", a.main)
                assert response.status_code == 400

    def test_cannot_gain_through_roles(self, a, head_manager):
        strong = make_role(a, "Strong", [P.SALARY_MANAGE])
        own = make_role(a, "Own", [P.ORDER_VIEW])
        assign(a, a.head_manager_membership, own, None)
        shared = make_role(a, "Shared", [P.ORDER_VIEW])
        assign(a, a.manager_membership, shared, a.main)
        self.start()

        def role(*permissions, may_give=(), **more):
            return {"name": "New", "permissions": permissions, "may_give": may_give, **more}

        self.refused(
            a,
            head_manager.post("roles/", role("salary.manage", tier="employee")),
            head_manager.post("roles/", role("refund.create", tier="employee")),
            head_manager.post("roles/", role("order.view", tier="manager")),
            head_manager.put(f"roles/{a.roles['Waiter'].id}/", role("refund.create")),
            head_manager.put(f"roles/{a.roles['Manager'].id}/", role("order.view")),
            head_manager.post(f"roles/{a.roles['Manager'].id}/remove/"),
            # Even weakening or deleting a role is refused if it is above them.
            head_manager.put(f"roles/{strong.id}/", role("order.view")),
            head_manager.post(f"roles/{strong.id}/remove/"),
            # A role that another manager holds.
            head_manager.put(f"roles/{shared.id}/", role()),
        )
        response = head_manager.put(f"roles/{own.id}/", role("order.view", "bill.view"))
        self.refused(a, response, expected="own_access")

    def test_cannot_change_a_role_held_where_they_manage_nobody(self, a):
        """May define roles everywhere, but manages staff at the main branch only."""
        permissions = [P.ROLE_MANAGE, P.ORDER_VIEW, P.TABLE_VIEW]
        definer = make_role(a, "Definer", permissions, "manager", may_give=permissions)
        lead = make_role(a, "Lead", [P.STAFF_MANAGE], "manager")
        actor = Actor(make_member(a, "x", (definer, None), (lead, a.main)).user, a)
        here, there = make_role(a, "Here", [P.ORDER_VIEW]), make_role(a, "There", [P.ORDER_VIEW])
        make_member(a, "y", (here, a.main))
        make_member(a, "z", (there, a.second))
        change = {"permissions": ["table.view"], "may_give": []}
        allowed = actor.put(f"roles/{here.id}/", {**change, "name": "Here"})
        assert allowed.status_code == 200
        self.start()
        self.refused(a, actor.put(f"roles/{there.id}/", {**change, "name": "There"}))

    def test_cannot_undo_what_an_owner_decided(self, a, owner, head_manager):
        waiter, floater = a.waiter_membership, a.floater_membership
        owner.set_override(waiter, "order.create", "deny", None)
        owner.post(f"members/{floater.id}/suspend/")
        with tenant_context(a.id):
            rule = waiter.overrides.get()
        self.start()
        self.refused(
            a,
            head_manager.set_override(waiter, "order.create", "allow", None),
            head_manager.set_override(waiter, "order.create", "deny", None),
            head_manager.post(f"members/{waiter.id}/overrides/{rule.id}/remove/"),
            head_manager.post(f"members/{floater.id}/reinstate/"),
            # Removing and inviting again would have the same effect.
            head_manager.post(f"members/{waiter.id}/remove/"),
            head_manager.post(f"members/{floater.id}/remove/"),
        )

    def test_reinstating_gives_back_only_what_they_could_give(self, a, head_manager):
        role = make_role(a, "Refunds", [P.REFUND_CREATE])
        first = make_member(a, "x", (role, a.main))
        second = make_member(a, "y", (a.roles["Waiter"], a.main))
        override(a, second, P.REFUND_CREATE, "allow")
        for member in (first, second):
            assert head_manager.post(f"members/{member.id}/suspend/").status_code == 200
        self.start()
        self.refused(
            a,
            head_manager.post(f"members/{first.id}/reinstate/"),
            head_manager.post(f"members/{second.id}/reinstate/"),
        )

    def test_lifting_a_denial_counts_as_giving(self, a, head_manager):
        rule = override(a, a.waiter_membership, P.REFUND_CREATE, "deny")
        self.start()
        path = f"members/{a.waiter_membership.id}/overrides/{rule.id}/remove/"
        self.refused(a, head_manager.post(path))

    def test_ids_from_another_restaurant_do_not_exist(self, a, b, owner, head_manager):
        self.start()
        other = snapshot(b)
        for actor in (owner, head_manager):
            for role, branch in [
                (b.roles["Waiter"], a.main),
                (a.roles["Waiter"], b.main),
            ]:
                assert actor.add_role(a.waiter_membership, role, branch).status_code == 400
                assert actor.invite("new@example.com", role, branch).status_code == 400
            response = actor.set_override(a.waiter_membership, "bill.view", "deny", b.main)
            assert response.status_code == 400
            for response in actor.every_change_to(b.waiter_membership)[:6]:
                assert response.status_code == 404
            assert actor.get(f"members/{b.waiter_membership.id}/").status_code == 404
            role = {"name": "New", "permissions": [], "may_give": []}
            assert actor.put(f"roles/{b.roles['Waiter'].id}/", role).status_code == 404
            assert actor.post(f"roles/{b.roles['Waiter'].id}/remove/").status_code == 404
        assert snapshot(b) == other


class TestManagerAtWork:
    def test_full_path_within_the_branch(self, a, manager):
        member = make_member(a, "x", (a.roles["Waiter"], a.main))
        access = lambda: access_of(a, member)  # noqa: E731
        assert manager.add_role(member, a.roles["Chef"], a.main).status_code == 200
        assert access().has(P.KITCHEN_VIEW, a.main.id)
        assert manager.add_role(member, a.roles["Chef"], a.main).status_code == 409

        assert manager.set_override(member, "payment.record", "allow", a.main).status_code == 200
        assert access().has(P.PAYMENT_RECORD, a.main.id)
        response = manager.set_override(member, "payment.record", "deny", a.main)
        assert not access().has(P.PAYMENT_RECORD, a.main.id)
        [rule] = response.json()["overrides"]
        assert (
            manager.post(f"members/{member.id}/overrides/{rule['id']}/remove/").status_code == 200
        )

        chef = next(x for x in response.json()["assignments"] if x["role"]["name"] == "Chef")
        assert manager.post(f"members/{member.id}/roles/{chef['id']}/remove/").status_code == 200
        assert not access().has(P.KITCHEN_VIEW, a.main.id)

        person = Actor(member.user, a)
        assert person.get("access/").status_code == 200
        assert manager.post(f"members/{member.id}/suspend/").json()["status"] == "suspended"
        assert person.get("access/").status_code == 404
        assert manager.post(f"members/{member.id}/reinstate/").json()["status"] == "active"
        assert person.get("access/").status_code == 200
        assert manager.post(f"members/{member.id}/remove/").status_code == 204
        assert person.get("access/").status_code == 404
        assert manager.get(f"members/{member.id}/").status_code == 404

    def test_sees_only_staff_and_details_of_own_branch(self, a, manager, head_manager):
        both = make_member(a, "x", (a.roles["Waiter"], a.main), (a.roles["Chef"], a.second))
        make_member(a, "y", (a.roles["Waiter"], a.second))
        override(a, both, P.BILL_VIEW, "deny", a.second)

        def names(actor):
            return {m["full_name"] for m in actor.get("members/").json()["results"]}

        assert names(manager) == {"waiter-a", "floater-a", "manager-a", "head_manager-a", "x"}
        assert names(head_manager) >= {"x", "y", "unassigned-a", "owner-a"}
        seen = manager.get(f"members/{both.id}/").json()
        assert [x["role"]["name"] for x in seen["assignments"]] == ["Waiter"]
        assert seen["overrides"] == []
        assert len(head_manager.get(f"members/{both.id}/").json()["assignments"]) == 2
        with tenant_context(a.id):
            hidden = Membership.objects.get(user__full_name="y")
        assert manager.get(f"members/{hidden.id}/").status_code == 404

    def test_owner_marks_decide_what_a_manager_may_pass_on(self, a, owner, head_manager):
        role = make_role(a, "Refunds", [P.REFUND_CREATE])
        assert head_manager.add_role(a.waiter_membership, role, a.main).status_code == 403
        manager_role = owner.get("roles/").json()["results"][0]
        assert manager_role["name"] == "Manager"
        change = {
            "name": "Manager",
            "permissions": manager_role["permissions"],
            "may_give": [*manager_role["may_give"], "refund.create"],
        }
        assert owner.put(f"roles/{manager_role['id']}/", change).status_code == 200
        assert head_manager.add_role(a.waiter_membership, role, a.main).status_code == 200

    def test_head_manager_can_define_employee_roles_within_limits(self, a, head_manager):
        new = {"name": "Host", "permissions": ["table.view"], "may_give": []}
        created = head_manager.post("roles/", {**new, "tier": "employee"})
        assert created.status_code == 201
        path = f"roles/{created.json()['id']}/"
        changed = head_manager.put(path, {**new, "permissions": ["table.view", "order.view"]})
        assert changed.json()["permissions"] == ["order.view", "table.view"]
        assert head_manager.post(f"{path}remove/").status_code == 204


class TestOwner:
    def test_custom_roles(self, a, owner):
        new = {
            "name": "Bar lead",
            "tier": "manager",
            "permissions": ["staff.view", "staff.manage", "order.view"],
            "may_give": ["order.view"],
        }
        created = owner.post("roles/", new)
        assert created.status_code == 201
        assert created.json()["may_give"] == ["order.view"]
        same_name = owner.post("roles/", {**new, "name": "BAR LEAD"})
        assert list(same_name.json()["error"]["fields"]) == ["name"]
        assert len(owner.get("roles/").json()["results"]) == 7
        offered = {p["name"] for p in owner.get("permissions/").json()["results"]}
        assert offered == ALLOWED_IN["manager"]

    @pytest.mark.parametrize(
        ("change", "field"),
        [
            ({"permissions": ["restaurant.settings"]}, "permissions"),
            ({"permissions": ["staff.manage"]}, "permissions"),
            ({"permissions": ["made.up"]}, "permissions.0"),
            ({"may_give": ["order.view"]}, "may_give"),
            ({"tier": "manager", "may_give": ["bill.view"]}, "may_give"),
            ({"tier": "owner"}, "tier"),
            ({"name": ""}, "name"),
            ({"name": "waiter"}, "name"),
        ],
    )
    def test_invalid_roles(self, owner, change, field):
        new = {"name": "New", "tier": "employee", "permissions": ["order.view"], "may_give": []}
        response = owner.post("roles/", new | change)
        assert response.status_code == 400
        assert list(response.json()["error"]["fields"]) == [field]

    def test_assigns_managers_to_branches_and_can_undo_them(self, a, owner, manager):
        member = a.waiter_membership
        assert owner.add_role(member, a.roles["Manager"], a.second).status_code == 200
        new_manager = Actor(a.waiter, a)
        chef = a.roles["Chef"]
        assert new_manager.add_role(a.unassigned_membership, chef, a.second).status_code == 200
        assert new_manager.add_role(a.unassigned_membership, chef, a.main).status_code == 403

        manager.set_override(a.unassigned_membership, "bill.view", "allow", a.main)
        with tenant_context(a.id):
            given = a.unassigned_membership.overrides.get()
            power = member.branch_assignments.get(role=a.roles["Manager"])
        path = f"members/{a.unassigned_membership.id}/overrides/{given.id}/remove/"
        assert owner.post(path).status_code == 200
        assert owner.post(f"members/{member.id}/roles/{power.id}/remove/").status_code == 200
        assert new_manager.add_role(a.unassigned_membership, chef, a.second).status_code == 403

    def test_role_in_use_cannot_be_deleted(self, a, owner):
        response = owner.post(f"roles/{a.roles['Waiter'].id}/remove/")
        assert (response.status_code, code(response)) == (409, "role_in_use")
        assert owner.post(f"roles/{a.roles['Receptionist'].id}/remove/").status_code == 204

    def test_changing_a_role_applies_at_once(self, a, owner):
        owner.put(
            f"roles/{a.roles['Waiter'].id}/",
            {"name": "Waiter", "permissions": ["table.view"], "may_give": []},
        )
        [branch] = Actor(a.waiter, a).get("access/").json()["branches"]
        assert branch["permissions"] == ["table.view"]

    def test_owner_cannot_lock_themselves_out(self, a, owner):
        with tenant_context(a.id):
            own = Membership.objects.get(is_owner=True)
            second = Membership.objects.create(
                restaurant=a.restaurant, user=make_user("second"), is_owner=True
            )
        before = snapshot(a)
        for target in (own, second):
            assert {r.status_code for r in owner.every_change_to(target)} == {403}
        assert snapshot(a) == before

    def test_role_choice_must_name_the_branch(self, a, owner):
        """Leaving it out must not quietly mean every branch."""
        data = {"role_id": str(a.roles["Waiter"].id)}
        response = owner.post(f"members/{a.unassigned_membership.id}/roles/", data)
        assert list(response.json()["error"]["fields"]) == ["branch_id"]


class TestInvitations:
    @pytest.fixture
    def invited(self, a, manager):
        assert manager.invite("New@Example.com", a.roles["Waiter"], a.main).status_code == 201
        with tenant_context(a.id):
            return Membership.objects.get(status="invited")

    def token(self):
        run_jobs()
        [message] = mail.outbox
        return re.search(r"http://localhost:5173/join#token=(\S+)", message.body)[1]

    def accept(self, user, token):
        return sign_in(user).post("/auth/invitations/accept/", {"token": token})

    def test_full_path(self, a, invited, owner):
        token = self.token()
        assert mail.outbox[0].to == ["new@example.com"]
        assert "Restaurant a" in mail.outbox[0].body
        assert Browser().post("/auth/invitations/accept/", {"token": token}).status_code == 401

        user = make_user("new", password=PASSWORD)
        person = Actor(user, a)
        assert person.get("access/").status_code == 404  # An invitation alone is nothing.
        assert self.accept(user, token).json()["slug"] == "restaurant-a"
        assert [b["name"] for b in person.get("access/").json()["branches"]] == ["a main"]
        again = self.accept(user, token)
        assert (again.status_code, code(again)) == (400, "invalid_link")
        with tenant_context(a.id):
            invited.refresh_from_db()
        assert (invited.status, invited.invited_email) == ("active", "")

    def test_jobs_hold_only_ids(self, a, invited):
        token = self.token()
        [job] = DBTaskResult.objects.all()
        assert job.args_kwargs["kwargs"] == {
            "restaurant_id": str(a.id),
            "membership_id": str(invited.id),
        }
        assert token not in job.traceback

    def test_link_is_useless_to_others(self, a, invited):
        token = self.token()
        before = snapshot(a)
        response = self.accept(make_user("thief"), token)
        assert (response.status_code, code(response)) == (403, "wrong_account")
        for bad in ("junk", token[:-2] + "xx"):
            assert self.accept(make_user(f"u{len(bad)}"), bad).status_code == 400
        assert snapshot(a) == before

    def test_old_or_cancelled_links_stop_working(self, a, invited, manager, monkeypatch):
        token, user = self.token(), make_user("new")
        with monkeypatch.context() as patch:
            patch.setattr("apps.access.invitations.VALID_FOR", -1)
            assert self.accept(user, token).status_code == 400
        assert manager.post(f"members/{invited.id}/remove/").status_code == 204
        assert self.accept(user, token).status_code == 400
        with tenant_context(a.id):
            assert not Membership.objects.filter(id=invited.id).exists()

    def test_suspended_restaurant_sends_and_accepts_nothing(self, a, invited):
        token = make_invitation_token(invited)
        with tenant_context(a.id):
            Restaurant.objects.filter(id=a.id).update(status="suspended")
        run_jobs()
        assert mail.outbox == []
        assert self.accept(make_user("new"), token).status_code == 400

    def test_answer_does_not_reveal_whether_an_account_exists(self, a, owner):
        make_user("existing")
        answers = []
        for email in ("existing@example.com", "nobody@example.com"):
            body = owner.invite(email, a.roles["Waiter"], a.main).json()
            answers.append({k: v for k, v in body.items() if k not in ("id", "email")})
            [assignment] = answers[-1].pop("assignments")
            assert assignment["branch"]["name"] == "a main"
        assert answers[0] == answers[1]
        assert answers[0]["full_name"] == ""

    def test_nobody_is_invited_twice(self, a, invited, owner):
        for email in ("new@example.com", a.waiter.email, a.owner.email):
            response = owner.invite(email, a.roles["Waiter"], a.main)
            assert (response.status_code, code(response)) == (409, "already_member")

    def test_coming_back_starts_afresh(self, a, owner):
        member = a.waiter_membership
        owner.set_override(member, "refund.create", "allow", None)
        assert owner.post(f"members/{member.id}/remove/").status_code == 204
        owner.invite(a.waiter.email, a.roles["Chef"], a.second)
        assert self.accept(a.waiter, self.token()).status_code == 200
        [branch] = Actor(a.waiter, a).get("access/").json()["branches"]
        assert branch["name"] == "a second"
        assert branch["permissions"] == sorted(DEFAULT_EMPLOYEE_ROLES["Chef"])

    def test_limits(self, a, owner, monkeypatch):
        monkeypatch.setattr(views, "INVITATIONS_PER_DAY", 2)
        statuses = [
            owner.invite(f"p{i}@example.com", a.roles["Waiter"], a.main).status_code
            for i in range(3)
        ]
        assert statuses == [201, 201, 429]
        RateLimit.objects.all().delete()
        monkeypatch.setattr(views, "INVITATIONS_PER_DAY", 100)
        statuses = []
        for _ in range(4):
            response = owner.invite("same@example.com", a.roles["Waiter"], a.main)
            statuses.append(response.status_code)
            if response.status_code == 201:
                owner.post(f"members/{response.json()['id']}/remove/")
        assert statuses == [201, 201, 201, 429]


class TestRestaurantAuditLog:
    def entries(self, owner, query=""):
        return owner.get(f"audit-log/{query}").json()["results"]

    def test_every_kind_of_change_is_recorded(self, a, owner, manager):
        member = a.waiter_membership
        manager.invite("new@example.com", a.roles["Waiter"], a.main)
        added = manager.add_role(member, a.roles["Chef"], a.main).json()
        rule = manager.set_override(member, "bill.view", "deny", a.main).json()["overrides"][0]
        manager.post(f"members/{member.id}/overrides/{rule['id']}/remove/")
        manager.post(f"members/{member.id}/roles/{added['assignments'][-1]['id']}/remove/")
        manager.post(f"members/{member.id}/suspend/")
        manager.post(f"members/{member.id}/reinstate/")
        role = {"name": "Host", "permissions": ["table.view"], "may_give": []}
        created = owner.post("roles/", {**role, "tier": "employee"}).json()
        owner.put(f"roles/{created['id']}/", {**role, "name": "Greeter", "permissions": []})
        owner.post(f"roles/{created['id']}/remove/")
        owner.post(f"members/{member.id}/remove/")

        found = [(e["action"], e["actor"], e["details"]) for e in reversed(self.entries(owner))]
        override_details = {"permission": "bill.view", "effect": "deny", "branch": "a main"}
        chef = {"role": "Chef", "branch": "a main"}
        assert found == [
            ("member.invited", "manager-a", {"roles": ["Waiter: a main"]}),
            ("member.role_added", "manager-a", chef),
            ("member.override_set", "manager-a", override_details),
            ("member.override_removed", "manager-a", override_details),
            ("member.role_removed", "manager-a", chef),
            ("member.suspended", "manager-a", {}),
            ("member.reinstated", "manager-a", {}),
            (
                "role.created",
                "owner-a",
                {"name": "Host", "tier": "employee", "permissions": ["table.view"], "may_give": []},
            ),
            (
                "role.changed",
                "owner-a",
                {
                    "name_before": "Host",
                    "name_after": "Greeter",
                    "permissions_added": [],
                    "permissions_removed": ["table.view"],
                    "may_give_added": [],
                    "may_give_removed": [],
                },
            ),
            ("role.removed", "owner-a", {"name": "Greeter"}),
            ("member.removed", "owner-a", {"roles": ["Waiter: a main"]}),
        ]
        targets = {e["target_name"] for e in self.entries(owner, f"?target_id={member.id}")}
        assert targets == {"waiter-a"}

    def test_refused_attempts_are_visible_to_the_owner(self, a, owner, manager):
        manager.add_role(a.manager_membership, a.roles["Chef"], a.main)
        [entry] = self.entries(owner)
        assert (entry["action"], entry["actor"]) == ("access.denied", "manager-a")
        assert entry["details"]["reason"] == "own_access"

    def test_shows_no_addresses_emails_or_other_restaurants(self, a, b, owner):
        owner.invite("private@example.com", a.roles["Waiter"], a.main)
        Actor(b.owner, b).invite("other@example.com", b.roles["Waiter"], b.main)
        sign_in(b.owner).get(f"/restaurants/{a.id}/")  # An outsider: a platform event.
        [entry] = self.entries(owner)
        assert set(entry) == {
            "id", "created_at", "action", "actor", "target_type", "target_id", "target_name",
            "details",
        }  # fmt: skip
        with tenant_context(a.id):
            [stored] = AuditLog.objects.all()
        assert stored.ip is None
        assert "private@example.com" not in str(stored.details)

    def test_platform_cannot_see_it(self, a, owner):
        from .test_platform_staff import make_staff

        owner.invite("new@example.com", a.roles["Waiter"], a.main)
        platform = sign_in(make_staff("boss", "owner").user)
        results = platform.get("/platform/audit-log/").json()["results"]
        assert not [e for e in results if e["action"].startswith("member.")]

    def test_cannot_be_written(self, owner):
        for method in ("post", "put", "patch", "delete"):
            response = owner.browser.post(f"{owner.base}/audit-log/", {}, method=method)
            assert response.status_code == 403

    def test_change_without_record_is_undone(self, a, owner, monkeypatch):
        def broken(*args, **kwargs):
            raise RuntimeError

        before = snapshot(a)
        monkeypatch.setattr("apps.access.management.record", broken)
        owner.browser.client.raise_request_exception = False
        for response in owner.every_change_to(a.waiter_membership):
            assert response.status_code in (409, 500)
        assert owner.invite("n@example.com", a.roles["Waiter"], None).status_code == 500
        assert snapshot(a) == before


@pytest.mark.django_db(transaction=True)
def test_power_taken_away_during_a_request_no_longer_counts(a):
    """The manager passes the first check, then loses the role before the change is made."""
    result = {}

    def act():
        try:
            response = Actor(a.manager, a).add_role(a.waiter_membership, a.roles["Chef"], a.main)
            result["status"] = response.status_code
        finally:
            connection.close()

    def is_waiting():
        with connection.cursor() as cursor:
            cursor.execute(
                # Not pg_stat_activity, which stays frozen during a transaction.
                "SELECT count(*) FROM pg_locks WHERE NOT granted AND pid <> pg_backend_pid()"
            )
            return cursor.fetchone()[0]

    thread = threading.Thread(target=act)
    with transaction.atomic(), tenant_context(a.id):
        Restaurant.objects.select_for_update(no_key=True).get(id=a.id)
        a.manager_membership.branch_assignments.all().delete()
        thread.start()
        deadline = time.monotonic() + 20
        while not is_waiting():
            assert time.monotonic() < deadline, "the request never reached the lock"
            time.sleep(0.02)
    thread.join(20)
    assert result == {"status": 403}
    with tenant_context(a.id):
        assert a.waiter_membership.branch_assignments.count() == 1
