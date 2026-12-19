from dataclasses import dataclass

from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.exceptions import PermissionDenied
from rest_framework.views import APIView

from apps.accounts.reauth import check_recent_password
from apps.accounts.two_factor import TwoFactorRequired, is_missing

from .models import PlatformStaff
from .permissions import PlatformPermission, effective_permissions


@dataclass(frozen=True)
class PlatformAccess:
    role: str
    permissions: frozenset[PlatformPermission]


def resolve_platform_access(user):
    """Return what the user may do on the platform, or None if they are not active staff."""
    staff = PlatformStaff.objects.filter(user_id=user.pk, is_active=True).first()
    if staff is None:
        return None
    granted = staff.granted_permissions.values_list("permission", flat=True)
    return PlatformAccess(staff.role, effective_permissions(staff.role, granted))


@method_decorator(never_cache, name="dispatch")
class PlatformAPIView(APIView):
    """Base for every endpoint under /platform/. Access is looked up on each request."""

    # Every view must set this. While it is None, everyone is refused, even the Owner.
    required_permission = None
    # Methods that also need the password to have been confirmed in the last few minutes.
    recent_password_for = frozenset()

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        access = resolve_platform_access(request.user)
        if access is None or self.required_permission not in access.permissions:
            raise PermissionDenied()
        self.access = access
        if is_missing(request.user):
            raise TwoFactorRequired()
        check_recent_password(request, self.recent_password_for)
