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
    ACCESS_DENIED = "access.denied"
    OWNER_CREATED = "platform.owner_created"
    STAFF_APPOINTED = "platform.staff_appointed"
    STAFF_CHANGED = "platform.staff_changed"
    STAFF_REMOVED = "platform.staff_removed"
    RESTAURANT_SUSPENDED = "restaurant.suspended"
    RESTAURANT_REINSTATED = "restaurant.reinstated"
    # Used once applications exist (Phase 1, step 5).
    APPLICATION_APPROVED = "application.approved"
    APPLICATION_REJECTED = "application.rejected"


# The only details each action may carry. Anything else is an error, so a password, token
# or whole request can never end up here by accident. Never add a field for a secret.
DETAILS = {
    Action.LOGIN_BLOCKED: {"limit"},
    Action.ACCESS_DENIED: {"reason", "method", "route"},
    Action.OWNER_CREATED: {"operator", "new_account"},
    Action.STAFF_APPOINTED: {"role", "permissions"},
    Action.STAFF_CHANGED: {"role_before", "role_after", "permissions_before", "permissions_after"},
    Action.STAFF_REMOVED: {"role", "permissions"},
    Action.RESTAURANT_SUSPENDED: {"reason"},
    Action.APPLICATION_REJECTED: {"reason"},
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


def record(action, *, actor, request=None, target=None, restaurant_id=None, **details):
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
    agent = request.META.get("HTTP_USER_AGENT", "") if request else ""
    return AuditLog.objects.create(
        action=action,
        source="api" if request else "command",
        actor=actor,
        target_type=target_type,
        target_id=target_id,
        restaurant_id=restaurant_id,
        ip=client_ip(request) if request else None,
        user_agent="".join(c for c in agent if c.isprintable())[:200],
        details=details,
    )
