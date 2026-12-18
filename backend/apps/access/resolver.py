"""Works out what a signed-in person may reach in the current restaurant."""

from dataclasses import dataclass
from uuid import UUID

from apps.tenancy.context import user_context
from apps.tenancy.models import Branch, Restaurant

from .models import Membership


@dataclass(frozen=True)
class TenantAccess:
    membership: Membership
    restaurant: Restaurant
    branch_ids: frozenset[UUID] | None  # None means every branch.

    @property
    def is_owner(self):
        return self.membership.is_owner

    def can_access_branch(self, branch_id):
        return self.branch_ids is None or branch_id in self.branch_ids

    def branches(self):
        queryset = Branch.objects.all()
        if self.branch_ids is not None:
            queryset = queryset.filter(id__in=self.branch_ids)
        return queryset


def resolve_access(user):
    """Return the user's access, or None if they are not an active member."""
    membership = (
        Membership.objects.select_related("restaurant")
        .filter(user_id=user.pk, status=Membership.Status.ACTIVE)
        .first()
    )
    if membership is None:
        return None
    branch_ids = None
    if not membership.is_owner:
        assigned = set(membership.branch_assignments.values_list("branch_id", flat=True))
        if None not in assigned:
            branch_ids = frozenset(assigned)
    return TenantAccess(membership, membership.restaurant, branch_ids)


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
