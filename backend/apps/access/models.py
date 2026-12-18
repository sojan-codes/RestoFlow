from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

from apps.tenancy.models import Branch, TenantModel

# Links between tenant tables use db_constraint=False because a composite foreign key in the
# migration replaces Django's own (see apps/tenancy/operations.py).


class Membership(TenantModel):
    """A person's place at a restaurant.

    It starts as an invitation, which has an email address but no person yet. A removed
    member stays as a row for history. If they come back, they get a new one.
    """

    class Status(models.TextChoices):
        INVITED = "invited"
        ACTIVE = "active"
        SUSPENDED = "suspended"
        REMOVED = "removed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    # Only while invited. Cleared afterwards, since the account has the address.
    invited_email = models.EmailField(blank=True)
    is_owner = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    # A manager must not undo a suspension made by an owner.
    suspended_by_owner = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["restaurant", "user"],
                condition=~models.Q(status="removed"),
                name="membership_once",
            ),
            models.UniqueConstraint(
                fields=["restaurant", "invited_email"],
                condition=models.Q(status="invited"),
                name="invitation_once",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["invited", "active", "suspended", "removed"]),
                name="membership_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="invited", user=None, is_owner=False)
                    & ~models.Q(invited_email="")
                )
                | (
                    ~models.Q(status="invited")
                    & models.Q(user__isnull=False)
                    & models.Q(invited_email="")
                ),
                name="membership_person_or_invitation",
            ),
        ]


class Role(TenantModel):
    """A named set of permissions, defined by the restaurant.

    The tier cannot change later, because it decides who may manage the people holding it.
    """

    class Tier(models.TextChoices):
        MANAGER = "manager"
        EMPLOYEE = "employee"

    name = models.CharField(max_length=60)
    tier = models.CharField(max_length=20, choices=Tier.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint("restaurant", Lower("name"), name="role_name_once"),
            models.CheckConstraint(
                condition=models.Q(tier__in=["manager", "employee"]), name="role_tier_valid"
            ),
        ]

    def __str__(self):
        return self.name


class RolePermission(TenantModel):
    role = models.ForeignKey(
        Role, on_delete=models.CASCADE, related_name="permissions", db_constraint=False
    )
    permission = models.CharField(max_length=60)
    # Whether a manager holding this role may pass the permission on. Set by the owner.
    can_delegate = models.BooleanField(default=False)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["role", "permission"], name="role_permission_once"),
        ]


class BranchAssignment(TenantModel):
    """The role a member holds at one branch, or at every branch when branch is empty.

    Someone can hold several roles, at the same or different branches. Owners need none.
    """

    membership = models.ForeignKey(
        Membership,
        on_delete=models.CASCADE,
        related_name="branch_assignments",
        db_constraint=False,
    )
    # PROTECT, never SET_NULL: empty means "all branches", so clearing it would widen access.
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    role = models.ForeignKey(
        Role, on_delete=models.PROTECT, related_name="assignments", db_constraint=False
    )

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["membership", "branch", "role"],
                name="branch_assignment_once",
                nulls_distinct=False,
            ),
        ]


class PermissionOverride(TenantModel):
    """An exception for one person: allows or denies one permission, whatever their roles say.

    An empty branch means every branch where the person has a role. A denial always wins.
    """

    class Effect(models.TextChoices):
        ALLOW = "allow"
        DENY = "deny"

    membership = models.ForeignKey(
        Membership, on_delete=models.CASCADE, related_name="overrides", db_constraint=False
    )
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    permission = models.CharField(max_length=60)
    effect = models.CharField(max_length=10, choices=Effect.choices)
    # A manager must not undo an exception made by an owner.
    set_by_owner = models.BooleanField()

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["membership", "branch", "permission"],
                name="permission_override_once",
                nulls_distinct=False,
            ),
            models.CheckConstraint(
                condition=models.Q(effect__in=["allow", "deny"]),
                name="permission_override_effect_valid",
            ),
        ]


class OwnershipChange(TenantModel):
    """A planned change of who owns the restaurant. See apps/access/ownership.py."""

    class Kind(models.TextChoices):
        FIRST = "first"  # The owner of a newly approved restaurant.
        ADD = "add"
        TRANSFER = "transfer"
        REMOVE = "remove"
        RECOVERY = "recovery"

    class Status(models.TextChoices):
        UNCONFIRMED = "unconfirmed"  # The owner who asked must open the link sent to them.
        WAITING = "waiting"  # The new owner must accept.
        COMPLETED = "completed"
        CANCELLED = "cancelled"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    status = models.CharField(max_length=20, choices=Status.choices)
    # Of the new owner. Cleared when the change is over.
    email = models.EmailField(blank=True)
    # Empty when the platform started it.
    requested_by = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    # The owner to remove.
    target = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    replaces_owners = models.BooleanField(default=False)
    not_before = models.DateTimeField(null=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(kind__in=["first", "add", "transfer", "remove", "recovery"])
                & models.Q(status__in=["unconfirmed", "waiting", "completed", "cancelled"]),
                name="ownership_change_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(kind="recovery") | models.Q(not_before__isnull=False),
                name="ownership_recovery_must_wait",
            ),
            models.UniqueConstraint(
                fields=["restaurant"],
                condition=models.Q(kind="recovery", status="waiting"),
                name="ownership_one_recovery",
            ),
        ]
