from django.conf import settings
from django.db import models

from apps.tenancy.models import Branch, TenantModel


class Membership(TenantModel):
    """A person who works at a restaurant."""

    class Status(models.TextChoices):
        ACTIVE = "active"
        SUSPENDED = "suspended"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    is_owner = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["restaurant", "user"], name="membership_once"),
            models.CheckConstraint(
                condition=models.Q(status__in=["active", "suspended"]),
                name="membership_status_valid",
            ),
        ]


class BranchAssignment(TenantModel):
    """Lets a member work at one branch, or at all of them when branch is empty.

    Phase 1 step 4 adds the role held there. Owners need no assignment.
    """

    membership = models.ForeignKey(
        Membership,
        on_delete=models.CASCADE,
        related_name="branch_assignments",
        db_constraint=False,  # Replaced by a composite key in the migration.
    )
    # PROTECT, never SET_NULL: empty means "all branches", so clearing it would widen access.
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["membership", "branch"],
                name="branch_assignment_once",
                nulls_distinct=False,
            ),
        ]
