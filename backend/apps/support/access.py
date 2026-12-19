"""What platform staff may see in a restaurant that let them in."""

from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone

from apps.access.resolver import TenantAccess
from apps.audit.log import Action, record
from apps.audit.models import AuditLog
from apps.platform_admin.access import resolve_platform_access
from apps.platform_admin.permissions import PlatformPermission

from .models import AccessGrant

HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class SupportAccess(TenantAccess):
    """Looks like a member's access, without a membership and without any right to change."""

    granted: frozenset[str] = frozenset()

    is_owner = False
    is_manager = False
    branch_ids = None

    def permissions_at(self, branch_id):
        return self.granted

    def may_give_at(self, branch_id):
        return frozenset()


def resolve_support_access(request):
    """The access a grant gives to this person now, or None.

    Called inside the restaurant's context, for requests that only read. Everything is looked
    up each time, so ending a grant or removing the person from the platform works at once.
    """
    if request.method not in ("GET", "HEAD"):
        return None
    platform = resolve_platform_access(request.user)
    if platform is None or PlatformPermission.SUPPORT_HANDLE not in platform.permissions:
        return None
    grants = AccessGrant.objects.select_related("restaurant").filter(
        staff__user=request.user,
        status=AccessGrant.Status.ACTIVE,
        expires_at__gt=timezone.now(),
    )
    granted, restaurant = set(), None
    for grant in grants:
        restaurant = grant.restaurant
        for area in grant.areas:
            granted |= AccessGrant.OPENS[area]
    if restaurant is None:
        return None
    _record_use(request, restaurant)
    return SupportAccess(None, restaurant, (), (), frozenset(granted))


def _record_use(request, restaurant):
    """The owner sees which pages were opened. Screens reload often, so once an hour each."""
    route = request.resolver_match.route
    known = AuditLog.objects.filter(
        restaurant_id=restaurant.id,
        action=Action.SUPPORT_USED,
        actor=request.user,
        details__route=route,
        created_at__gte=timezone.now() - HOUR,
    )
    if not known.exists():
        record(
            Action.SUPPORT_USED,
            actor=request.user,
            request=request,
            target=restaurant,
            restaurant_id=restaurant.id,
            route=route,
        )
