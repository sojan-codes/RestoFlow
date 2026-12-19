"""Every change to who may do what inside a restaurant.

The rules are explained in docs/PERMISSIONS.md, section 5. In short, someone who is not an
owner can manage only employees, never themselves or other managers, only at branches where
they hold staff.manage, and can give only what an owner lets them pass on.

Each function locks the restaurant's access settings first and then looks up the actor's
own access again. So two changes at once cannot combine into something neither allows.
"""

from django.db.models.functions import Lower
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.audit.log import Action, record
from apps.core.errors import Conflict
from apps.core.live import access_changed
from apps.tenancy.context import current_restaurant_id
from apps.tenancy.models import Branch, Restaurant

from .models import BranchAssignment, Membership, PermissionOverride, Role, RolePermission
from .permissions import ALLOWED_IN, Permission
from .resolver import EVERYWHERE, load_access, resolve_access
from .tasks import send_invitation_email

Status = Membership.Status


class BeyondAuthority(PermissionDenied):
    default_code = "beyond_authority"
    default_detail = "You do not have the authority to do this."


class Change:
    """One change to access, made by the person behind the request."""

    def __init__(self, request):
        self.request = request
        restaurant = (
            # no_key: does not hold up unrelated new rows that refer to the restaurant.
            Restaurant.objects.select_for_update(no_key=True).get(id=current_restaurant_id())
        )
        self.actor = resolve_access(request.user)
        if self.actor is None or restaurant.status != Restaurant.Status.ACTIVE:
            raise PermissionDenied()

    # --- rules -----------------------------------------------------------------------

    def require_manage_at(self, branch_id):
        if not self.actor.has(Permission.STAFF_MANAGE, branch_id):
            raise BeyondAuthority("You do not manage staff at every branch this affects.")

    def require_manageable(self, member):
        """Only downwards: nobody manages themselves, an equal or someone above."""
        if member.id == self.actor.membership.id:
            raise BeyondAuthority("You cannot change your own access.", code="own_access")
        if member.is_owner:
            raise BeyondAuthority("An owner's access cannot be changed.", code="owner_protected")
        if not self.actor.is_owner and load_access(member).is_manager:
            raise BeyondAuthority("Only an owner can manage managers.")

    def require_manage_fully(self, member):
        """For changes that affect the person at every branch where they work."""
        for branch_id in {r.branch_id for r in load_access(member).roles} or {EVERYWHERE}:
            self.require_manage_at(branch_id)

    def require_may_give(self, permissions, branch_id):
        if not self.actor.is_owner and not permissions <= self.actor.may_give_at(branch_id):
            raise BeyondAuthority("This includes permissions you may not pass on.")

    def require_may_assign(self, role, branch_id):
        self.require_manage_at(branch_id)
        if not self.actor.is_owner and role.tier != Role.Tier.EMPLOYEE:
            raise BeyondAuthority("Only an owner can make someone a manager.")
        self.require_may_give({p.permission for p in role.permissions.all()}, branch_id)

    # --- lookups ---------------------------------------------------------------------

    def member(self, member_id):
        member = (
            Membership.objects.select_related("restaurant")
            .filter(id=member_id)
            .exclude(status=Status.REMOVED)
            .first()
        )
        if member is None:
            raise NotFound()
        self.require_manageable(member)
        return member

    def role(self, role_id):
        role = Role.objects.prefetch_related("permissions").filter(id=role_id).first()
        if role is None:
            raise ValidationError({"role_id": ["This role does not exist."]})
        return role

    def branch(self, branch_id):
        if branch_id is None:
            return None
        branch = Branch.objects.filter(id=branch_id).first()
        if branch is None:
            raise ValidationError({"branch_id": ["This branch does not exist."]})
        return branch

    def record(self, action, target, **details):
        access_changed(current_restaurant_id())
        record(
            action,
            actor=self.request.user,
            request=self.request,
            target=target,
            restaurant_id=current_restaurant_id(),
            **details,
        )


def _place(branch):
    return branch.name if branch else "Every branch"


def _held(member):
    """The roles a person holds, as text for the audit log."""
    assignments = member.branch_assignments.select_related("role", "branch")
    return sorted(f"{a.role.name}: {_place(a.branch)}" for a in assignments)


# --- members -------------------------------------------------------------------------------


def invite_member(*, request, email, assignments):
    change = Change(request)
    chosen = []
    for item in assignments:
        role, branch = change.role(item["role_id"]), change.branch(item["branch_id"])
        change.require_may_assign(role, item["branch_id"])
        chosen.append((role, branch))

    current = Membership.objects.exclude(status=Status.REMOVED)
    if current.filter(user__email=email).exists() or current.filter(invited_email=email).exists():
        raise Conflict("This person is already a member or invited.", code="already_member")
    change.actor.restaurant.require_room("max_members", current.count())
    member = Membership.objects.create(
        restaurant=change.actor.restaurant, invited_email=email, status=Status.INVITED
    )
    for role, branch in set(chosen):
        BranchAssignment.objects.create(
            restaurant=member.restaurant, membership=member, role=role, branch=branch
        )
    change.record(Action.MEMBER_INVITED, member, roles=_held(member))
    send_invitation_email.enqueue(
        restaurant_id=str(member.restaurant_id), membership_id=str(member.id)
    )
    return member


def suspend_member(*, request, member_id):
    change = Change(request)
    member = change.member(member_id)
    change.require_manage_fully(member)
    if member.status != Status.ACTIVE:
        raise Conflict("Only an active member can be suspended.", code="not_active")
    member.status, member.suspended_by_owner = Status.SUSPENDED, change.actor.is_owner
    member.save()
    change.record(Action.MEMBER_SUSPENDED, member)
    return member


def reinstate_member(*, request, member_id):
    change = Change(request)
    member = change.member(member_id)
    change.require_manage_fully(member)
    if member.status != Status.SUSPENDED:
        raise Conflict("This member is not suspended.", code="not_suspended")
    if not change.actor.is_owner:
        if member.suspended_by_owner:
            raise BeyondAuthority("An owner suspended this person.")
        # It gives back everything the person had, so each part must be theirs to give.
        for assignment in member.branch_assignments.select_related("role"):
            change.require_may_assign(assignment.role, assignment.branch_id)
        for override in member.overrides.filter(effect="allow"):
            change.require_may_give({override.permission}, override.branch_id)
    member.status, member.suspended_by_owner = Status.ACTIVE, False
    member.save()
    change.record(Action.MEMBER_REINSTATED, member)
    return member


def remove_member(*, request, member_id):
    change = Change(request)
    member = change.member(member_id)
    change.require_manage_fully(member)
    if not change.actor.is_owner and (
        member.suspended_by_owner or member.overrides.filter(set_by_owner=True).exists()
    ):
        # Otherwise removing and inviting again would undo what the owner decided.
        raise BeyondAuthority("An owner has restricted this person, so only an owner can do this.")
    change.record(Action.MEMBER_REMOVED, member, roles=_held(member))
    if member.status == Status.INVITED:
        member.delete()  # Nobody ever joined, so nothing is worth keeping.
        return
    member.branch_assignments.all().delete()
    member.overrides.all().delete()
    member.status, member.suspended_by_owner = Status.REMOVED, False
    member.save()


def add_role(*, request, member_id, role_id, branch_id):
    change = Change(request)
    member = change.member(member_id)
    role, branch = change.role(role_id), change.branch(branch_id)
    change.require_may_assign(role, branch_id)
    _, created = BranchAssignment.objects.get_or_create(
        restaurant=member.restaurant, membership=member, role=role, branch=branch
    )
    if not created:
        raise Conflict("This person already has this role there.", code="already_assigned")
    change.record(Action.MEMBER_ROLE_ADDED, member, role=role.name, branch=_place(branch))
    return member


def remove_role(*, request, member_id, assignment_id):
    change = Change(request)
    member = change.member(member_id)
    assignment = (
        member.branch_assignments.select_related("role", "branch").filter(id=assignment_id).first()
    )
    if assignment is None:
        raise NotFound()
    change.require_manage_at(assignment.branch_id)
    change.record(
        Action.MEMBER_ROLE_REMOVED,
        member,
        role=assignment.role.name,
        branch=_place(assignment.branch),
    )
    assignment.delete()
    return member


def set_override(*, request, member_id, permission, effect, branch_id):
    change = Change(request)
    member = change.member(member_id)
    branch = change.branch(branch_id)
    change.require_manage_at(branch_id)
    tier = "manager" if load_access(member).is_manager else "employee"
    if permission not in ALLOWED_IN[tier]:
        raise ValidationError({"permission": ["This person's roles can never include this."]})
    existing = member.overrides.filter(permission=permission, branch=branch).first()
    if effect == "allow" or (existing and existing.effect == "deny"):
        change.require_may_give({permission}, branch_id)
    _refuse_owner_override(change, existing)
    PermissionOverride.objects.update_or_create(
        restaurant=member.restaurant,
        membership=member,
        branch=branch,
        permission=permission,
        defaults={"effect": effect, "set_by_owner": change.actor.is_owner},
    )
    change.record(
        Action.MEMBER_OVERRIDE_SET,
        member,
        permission=permission,
        effect=effect,
        branch=_place(branch),
    )
    return member


def remove_override(*, request, member_id, override_id):
    change = Change(request)
    member = change.member(member_id)
    override = member.overrides.select_related("branch").filter(id=override_id).first()
    if override is None:
        raise NotFound()
    change.require_manage_at(override.branch_id)
    if override.effect == "deny":  # Lifting a denial gives the permission back.
        change.require_may_give({override.permission}, override.branch_id)
    _refuse_owner_override(change, override)
    change.record(
        Action.MEMBER_OVERRIDE_REMOVED,
        member,
        permission=override.permission,
        effect=override.effect,
        branch=_place(override.branch),
    )
    override.delete()
    return member


def _refuse_owner_override(change, override):
    if override and override.set_by_owner and not change.actor.is_owner:
        raise BeyondAuthority("An owner made this exception, so only an owner can change it.")


# --- roles ---------------------------------------------------------------------------------


def _check_role(change, tier, permissions, may_give):
    """Checks the content of a role. The whole role counts, not just what is new."""
    if refused := permissions - ALLOWED_IN[tier]:
        raise ValidationError(
            {"permissions": [f"{p} cannot be part of this role." for p in sorted(refused)]}
        )
    if may_give - permissions or (may_give and tier != Role.Tier.MANAGER):
        raise ValidationError(
            {"may_give": ["Only a manager role can pass on permissions, and only its own."]}
        )
    if not change.actor.is_owner:
        if tier != Role.Tier.EMPLOYEE:
            raise BeyondAuthority("Only an owner can define manager roles.")
        # Roles apply at every branch, so the authority must too.
        change.require_may_give(permissions, EVERYWHERE)


def _require_role_manager(change):
    if not change.actor.has(Permission.ROLE_MANAGE, EVERYWHERE):
        raise BeyondAuthority()


def _refuse_same_name(name, except_id=None):
    same = Role.objects.annotate(lower=Lower("name")).filter(lower=name.lower())
    if same.exclude(id=except_id).exists():
        raise ValidationError({"name": ["There is already a role with this name."]})


def _contents(role):
    rows = role.permissions.all()
    return {p.permission for p in rows}, {p.permission for p in rows if p.can_delegate}


def _save_permissions(role, permissions, may_give):
    RolePermission.objects.filter(role=role).delete()
    RolePermission.objects.bulk_create(
        RolePermission(
            restaurant_id=role.restaurant_id, role=role, permission=p, can_delegate=p in may_give
        )
        for p in sorted(permissions)
    )


def create_role(*, request, name, tier, permissions, may_give):
    change = Change(request)
    _require_role_manager(change)
    permissions, may_give = set(permissions), set(may_give)
    _check_role(change, tier, permissions, may_give)
    _refuse_same_name(name)
    role = Role.objects.create(restaurant=change.actor.restaurant, name=name, tier=tier)
    _save_permissions(role, permissions, may_give)
    change.record(
        Action.ROLE_CREATED,
        role,
        name=name,
        tier=tier,
        permissions=sorted(permissions),
        may_give=sorted(may_give),
    )
    return role


def _editable_role(change, role_id):
    _require_role_manager(change)
    role = Role.objects.prefetch_related("permissions").filter(id=role_id).first()
    if role is None:
        raise NotFound()
    if not change.actor.is_owner:
        _check_role(change, role.tier, *_contents(role))
        # Changing a role changes everyone who holds it, so all of them must be employees, at
        # branches this person manages. That also rules out the person making the change.
        holders = Membership.objects.filter(branch_assignments__role=role).distinct()
        for holder in holders.select_related("restaurant"):
            change.require_manageable(holder)
            change.require_manage_fully(holder)
    return role


def change_role(*, request, role_id, name, permissions, may_give):
    change = Change(request)
    role = _editable_role(change, role_id)
    permissions, may_give = set(permissions), set(may_give)
    _check_role(change, role.tier, permissions, may_give)
    _refuse_same_name(name, except_id=role.id)
    permissions_before, may_give_before = _contents(role)
    name_before, role.name = role.name, name
    role.save()
    _save_permissions(role, permissions, may_give)
    change.record(
        Action.ROLE_CHANGED,
        role,
        name_before=name_before,
        name_after=name,
        permissions_added=sorted(permissions - permissions_before),
        permissions_removed=sorted(permissions_before - permissions),
        may_give_added=sorted(may_give - may_give_before),
        may_give_removed=sorted(may_give_before - may_give),
    )
    return role


def delete_role(*, request, role_id):
    change = Change(request)
    role = _editable_role(change, role_id)
    if role.assignments.exists():
        raise Conflict("Someone still has this role.", code="role_in_use")
    change.record(Action.ROLE_REMOVED, role, name=role.name)
    role.delete()
