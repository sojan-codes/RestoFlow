"""Works out what a person may do in the current restaurant."""

from dataclasses import dataclass
from uuid import UUID

from apps.tenancy.context import user_context
from apps.tenancy.models import Branch, Restaurant

from .models import Membership
from .permissions import ALLOWED_IN, MANAGER_ONLY, Permission

EVERYWHERE = None  # Used in place of a branch ID.


@dataclass(frozen=True)
class HeldRole:
    branch_id: UUID | None
    tier: str
    permissions: frozenset[str]
    may_give: frozenset[str]


@dataclass(frozen=True)
class Override:
    branch_id: UUID | None
    permission: str
    allow: bool
    set_by_owner: bool


@dataclass(frozen=True)
class TenantAccess:
    membership: Membership
    restaurant: Restaurant
    roles: tuple[HeldRole, ...]
    overrides: tuple[Override, ...]

    @property
    def is_owner(self):
        return self.membership.is_owner

    @property
    def is_manager(self):
        return any(role.tier == "manager" for role in self.roles)

    @property
    def branch_ids(self):
        """The branches this person works at, or None for every branch."""
        ids = {role.branch_id for role in self.roles}
        return None if self.is_owner or EVERYWHERE in ids else frozenset(ids)

    def can_access_branch(self, branch_id):
        return self.branch_ids is None or branch_id in self.branch_ids

    def branches(self):
        queryset = Branch.objects.all()
        if self.branch_ids is not None:
            queryset = queryset.filter(id__in=self.branch_ids)
        return queryset

    def permissions_at(self, branch_id):
        """Permissions at one branch, or those held at every branch for EVERYWHERE."""
        if self.is_owner:
            return frozenset(Permission)
        roles = self._roles_at(branch_id)
        if not roles:
            return frozenset()  # An override alone never opens a branch.
        tier = "manager" if any(role.tier == "manager" for role in roles) else "employee"
        held = frozenset().union(*(role.permissions for role in roles))
        allowed = {
            e.permission for e in self.overrides if e.allow and e.branch_id in (None, branch_id)
        }
        denied = {
            e.permission
            for e in self.overrides
            # Denied at any branch means not held at every branch.
            if not e.allow and (branch_id is EVERYWHERE or e.branch_id in (None, branch_id))
        }
        return ((held | allowed) - denied) & ALLOWED_IN[tier]

    def may_give_at(self, branch_id):
        """Permissions this person may pass on to others at a branch, or at every branch."""
        if self.is_owner:
            return ALLOWED_IN["manager"]
        given = frozenset().union(
            *(role.may_give for role in self._roles_at(branch_id) if role.tier == "manager")
        )
        # Never more than they hold, and never the power to manage others.
        return (given & self.permissions_at(branch_id)) - MANAGER_ONLY

    def has(self, permission, branch_id=EVERYWHERE):
        return permission in self.permissions_at(branch_id)

    def branches_with(self, permission):
        """IDs of the branches where this person holds a permission, or None for every one."""
        if self.has(permission, EVERYWHERE):
            return None
        ids = self.branch_ids
        if ids is None:
            ids = Branch.objects.values_list("id", flat=True)
        return frozenset(i for i in ids if self.has(permission, i))

    def _roles_at(self, branch_id):
        return [role for role in self.roles if role.branch_id in (None, branch_id)]


def load_access(membership):
    """The access a membership would give, whatever its status."""
    roles = tuple(
        HeldRole(
            branch_id=assignment.branch_id,
            tier=assignment.role.tier,
            permissions=frozenset(p.permission for p in assignment.role.permissions.all()),
            may_give=frozenset(
                p.permission for p in assignment.role.permissions.all() if p.can_delegate
            ),
        )
        for assignment in membership.branch_assignments.select_related("role").prefetch_related(
            "role__permissions"
        )
    )
    overrides = tuple(
        Override(o.branch_id, o.permission, o.effect == "allow", o.set_by_owner)
        for o in membership.overrides.all()
    )
    return TenantAccess(membership, membership.restaurant, roles, overrides)


def resolve_access(user):
    """Return the user's access, or None if they are not an active member."""
    if user.pk is None:
        return None
    membership = (
        Membership.objects.select_related("restaurant")
        .filter(user_id=user.pk, status=Membership.Status.ACTIVE)
        .first()
    )
    return load_access(membership) if membership else None


def own_memberships(user):
    """A person's active memberships at every restaurant, including suspended restaurants."""
    with user_context(user.pk):
        return list(
            # The usual manager needs one restaurant. Here PostgreSQL's own_memberships
            # policy does the limiting.
            Membership._base_manager.select_related("restaurant")
            .filter(user_id=user.pk, status=Membership.Status.ACTIVE)
            .order_by("restaurant__name")
        )
