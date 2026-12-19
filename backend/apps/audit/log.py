"""The only way to write to the audit log."""

from enum import StrEnum

from apps.core.ratelimit import client_ip

from .models import AuditLog


class Action(StrEnum):
    REGISTERED = "auth.registered"
    LOGIN = "auth.login"
    LOGIN_FAILED = "auth.login_failed"
    LOGIN_BLOCKED = "auth.login_blocked"
    LOGOUT = "auth.logout"
    PASSWORD_RESET = "auth.password_reset"  # noqa: S105
    PASSWORD_CHANGED = "auth.password_changed"  # noqa: S105
    REAUTH_FAILED = "auth.confirmation_failed"
    TWO_FACTOR_ON = "auth.two_factor_on"
    TWO_FACTOR_OFF = "auth.two_factor_off"
    TWO_FACTOR_RESET = "auth.two_factor_reset"
    RECOVERY_CODE_USED = "auth.recovery_code_used"
    ACCESS_DENIED = "access.denied"
    OWNER_CREATED = "platform.owner_created"
    STAFF_APPOINTED = "platform.staff_appointed"
    STAFF_CHANGED = "platform.staff_changed"
    STAFF_REMOVED = "platform.staff_removed"
    RESTAURANT_SUSPENDED = "restaurant.suspended"
    RESTAURANT_REINSTATED = "restaurant.reinstated"
    SETTING_CHANGED = "platform.setting_changed"
    PLAN_CHANGED = "restaurant.plan_changed"
    AUDIT_ARCHIVED = "audit.archived"
    MEMBER_INVITED = "member.invited"
    MEMBER_JOINED = "member.joined"
    MEMBER_SUSPENDED = "member.suspended"
    MEMBER_REINSTATED = "member.reinstated"
    MEMBER_REMOVED = "member.removed"
    MEMBER_ROLE_ADDED = "member.role_added"
    MEMBER_ROLE_REMOVED = "member.role_removed"
    MEMBER_OVERRIDE_SET = "member.override_set"
    MEMBER_OVERRIDE_REMOVED = "member.override_removed"
    ROLE_CREATED = "role.created"
    ROLE_CHANGED = "role.changed"
    ROLE_REMOVED = "role.removed"
    OWNERSHIP_REQUESTED = "ownership.requested"
    OWNERSHIP_CONFIRMED = "ownership.confirmed"
    OWNERSHIP_CANCELLED = "ownership.cancelled"
    OWNERSHIP_ADDED = "ownership.added"
    OWNERSHIP_REMOVED = "ownership.removed"
    OWNERSHIP_TRANSFERRED = "ownership.transferred"
    RECOVERY_STARTED = "ownership.recovery_started"
    RECOVERY_CANCELLED = "ownership.recovery_cancelled"
    EXPORT_REQUESTED = "export.requested"
    EXPORT_GENERATED = "export.generated"
    EXPORT_FAILED = "export.failed"
    EXPORT_DOWNLOADED = "export.downloaded"
    EXPORT_DELETED = "export.deleted"
    APPLICATION_APPROVED = "application.approved"
    APPLICATION_REJECTED = "application.rejected"
    BILL_VOIDED = "bill.voided"
    PAYMENT_REFUNDED = "payment.refunded"
    VISIT_UNPAID = "visit.left_unpaid"
    SUPPORT_REQUESTED = "support.access_requested"
    SUPPORT_GRANTED = "support.access_granted"
    SUPPORT_REFUSED = "support.access_refused"
    SUPPORT_ENDED = "support.access_ended"
    SUPPORT_USED = "support.access_used"
    SALARY_SET = "salary.set"
    SALARY_PAID = "salary.paid"
    # Ordinary records, such as dishes, tables and suppliers. The target says which kind.
    RECORD_ADDED = "record.added"
    RECORD_CHANGED = "record.changed"
    RECORD_REMOVED = "record.removed"


# The only details each action may carry. Anything else is an error, so a password, token
# or whole request can never end up here by accident. Never add a field for a secret, or
# for a person's email or name: the target's ID leads to them for as long as they exist.
DETAILS = {
    Action.LOGIN_BLOCKED: {"limit"},
    Action.ACCESS_DENIED: {"reason", "method", "route"},
    Action.OWNER_CREATED: {"operator", "new_account"},
    Action.STAFF_APPOINTED: {"role", "permissions"},
    Action.STAFF_CHANGED: {"role_before", "role_after", "permissions_before", "permissions_after"},
    Action.STAFF_REMOVED: {"role", "permissions"},
    Action.RESTAURANT_SUSPENDED: {"reason"},
    Action.APPLICATION_APPROVED: {"restaurant"},
    Action.APPLICATION_REJECTED: {"reason"},
    Action.OWNERSHIP_REQUESTED: {"kind"},
    Action.OWNERSHIP_CONFIRMED: {"kind"},
    Action.OWNERSHIP_CANCELLED: {"kind"},
    Action.OWNERSHIP_ADDED: {"kind"},
    Action.OWNERSHIP_TRANSFERRED: {"kind", "previous_owners"},
    Action.RECOVERY_STARTED: {"case", "methods", "replaces_owners"},
    Action.EXPORT_FAILED: {"reason"},
    Action.SETTING_CHANGED: {"setting", "before", "after"},
    Action.PLAN_CHANGED: {"before", "after"},
    Action.AUDIT_ARCHIVED: {"records", "through", "manifest"},
    Action.TWO_FACTOR_RESET: {"operator"},
    Action.MEMBER_INVITED: {"roles"},
    Action.MEMBER_REMOVED: {"roles"},
    Action.MEMBER_ROLE_ADDED: {"role", "branch"},
    Action.MEMBER_ROLE_REMOVED: {"role", "branch"},
    Action.MEMBER_OVERRIDE_SET: {"permission", "effect", "branch"},
    Action.MEMBER_OVERRIDE_REMOVED: {"permission", "effect", "branch"},
    Action.ROLE_CREATED: {"name", "tier", "permissions", "may_give"},
    Action.ROLE_CHANGED: {
        "name_before",
        "name_after",
        "permissions_added",
        "permissions_removed",
        "may_give_added",
        "may_give_removed",
    },
    Action.ROLE_REMOVED: {"name"},
    Action.BILL_VOIDED: {"number", "reason"},
    Action.PAYMENT_REFUNDED: {"amount", "method", "reason"},
    Action.VISIT_UNPAID: {"amount", "reason"},
    Action.SUPPORT_REQUESTED: {"areas", "hours", "reason"},
    Action.SUPPORT_GRANTED: {"areas", "hours", "by_platform"},
    Action.SUPPORT_REFUSED: {"areas", "hours"},
    Action.SUPPORT_ENDED: {"areas", "hours"},
    Action.SUPPORT_USED: {"route"},
    Action.RECORD_ADDED: {"name"},
    Action.RECORD_CHANGED: {"name", "fields", "changes"},
    Action.RECORD_REMOVED: {"name"},
}
MAX_TEXT = 500


def _check(action, details):
    if unexpected := details.keys() - DETAILS.get(action, set()):
        raise ValueError(f"{action} may not record {sorted(unexpected)}")
    for name, value in details.items():
        texts = value if isinstance(value, list) else [value]
        for text in texts:
            if not isinstance(text, (str, bool)) or len(str(text)) > MAX_TEXT:
                raise ValueError(f"{name} must be short text, true or false, or a list of those")


def record(action, *, actor, request=None, source=None, target=None, restaurant_id=None, **details):
    """Add one record.

    Call it in the same transaction as the change it describes, so that neither can exist
    without the other. `target` is a model instance or a ("type", id) pair. `actor` is None
    when nobody is signed in.
    """
    action = Action(action)
    _check(action, details)
    if target is None:
        target_type, target_id = "", None
    elif isinstance(target, tuple):
        target_type, target_id = target
    else:
        target_type, target_id = target._meta.model_name, target.pk
    return AuditLog.objects.create(
        action=action,
        source=source or ("api" if request else "command"),
        actor=actor,
        target_type=target_type,
        target_id=target_id,
        restaurant_id=restaurant_id,
        ip=client_ip(request) if request and restaurant_id is None else None,
        details=details,
    )
