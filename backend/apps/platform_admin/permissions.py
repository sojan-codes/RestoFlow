"""Platform permissions. They are separate from anything inside a restaurant.

None of them gives access to a restaurant's orders, customers, staff or finances. For that,
someone who handles support also needs a grant, see apps/support/access.py.
"""

from enum import StrEnum


class PlatformPermission(StrEnum):
    STAFF_MANAGE = "platform.staff.manage"
    SETTINGS_MANAGE = "platform.settings.manage"
    APPLICATION_REVIEW = "platform.application.review"
    RESTAURANT_VIEW = "platform.restaurant.view"
    RESTAURANT_MANAGE = "platform.restaurant.manage"
    ANALYTICS_VIEW = "platform.analytics.view"
    AUDIT_VIEW = "platform.audit.view"
    SUPPORT_HANDLE = "platform.support.handle"
    SUPPORT_ISSUE = "platform.support.issue"
    OWNERSHIP_RECOVER = "platform.ownership.recover"


P = PlatformPermission

# What the Owner may assign to each role. Whatever is missing here has no effect even if it
# is somehow stored, because effective_permissions() removes it.
ASSIGNABLE = {
    "admin": frozenset(P)
    - {P.STAFF_MANAGE, P.SETTINGS_MANAGE, P.OWNERSHIP_RECOVER, P.SUPPORT_ISSUE},
    "support": frozenset({P.RESTAURANT_VIEW, P.SUPPORT_HANDLE}),
}


def effective_permissions(role, granted):
    if role == "owner":
        return frozenset(P)
    return ASSIGNABLE.get(role, frozenset()) & frozenset(granted)
