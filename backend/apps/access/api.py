"""Base views for every endpoint under /restaurants/{restaurant_id}/.

tests/test_api_defaults.py fails if such a route does not use them, or does not say which
permission each of its methods needs.
"""

from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.views import APIView

from apps.accounts.reauth import check_recent_password
from apps.accounts.two_factor import TwoFactorRequired, is_missing
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Restaurant

from .permissions import Permission
from .resolver import EVERYWHERE, resolve_access

ANY_MEMBER = "any member"
# Also for platform staff whom the restaurant let in, whatever areas they were given. Only
# for what anyone needs to find their way: names of branches, the menu, one's own rights.
MEMBER_OR_SUPPORT = "any member, or platform support"


class TenantAPIView(APIView):
    """Runs the whole request in the restaurant's tenant context, after checking access."""

    # One entry per method: a Permission, or one of the two above. A method without one is
    # refused, even to the owner.
    required_permissions = {}

    # By default the permission must be held at every branch, because the endpoint is about
    # the whole restaurant. Set this to accept it at any branch. The endpoint must then limit
    # what it shows or changes to the branches where access.has() is true.
    any_branch = False

    # A Plan.Feature that the restaurant's plan must include, to change something or at all.
    feature = None
    feature_for_reading = False

    # Methods that also need the password to have been confirmed in the last few minutes.
    recent_password_for = frozenset()

    # Only for endpoints a suspended restaurant's owner still needs, such as data export.
    # Other members stay blocked.
    owner_access_while_suspended = False

    def dispatch(self, request, *args, **kwargs):
        with tenant_context(kwargs["restaurant_id"]):
            return super().dispatch(request, *args, **kwargs)

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)  # Sign-in and general permissions.
        access = resolve_access(request.user) or self.support_access(request)
        if access is None:
            # The same answer as for a restaurant that does not exist.
            request._request.denial_reason = "not_a_member"
            raise NotFound()
        request._request.member_of = access.restaurant.id  # For apps.audit.middleware.
        if access.restaurant.status != Restaurant.Status.ACTIVE and not (
            self.owner_access_while_suspended and access.is_owner
        ):
            raise PermissionDenied("This restaurant is suspended.", code="restaurant_suspended")
        self.access = access
        self.check_permission(request, *args, **kwargs)
        # Owners, and platform staff whom they let in, can do or see the most.
        if (access.is_owner or access.membership is None) and is_missing(request.user):
            raise TwoFactorRequired()
        self.check_feature(request)
        check_recent_password(request, self.recent_password_for)

    def check_feature(self, request):
        """Some plans leave things out. What was made before can still be seen."""
        if self.feature and (self.feature_for_reading or request.method not in ("GET", "HEAD")):
            self.access.restaurant.require_feature(self.feature)

    def support_access(self, request):
        # The support app builds on this one, so it is looked up only here.
        from apps.support.access import resolve_support_access

        return resolve_support_access(request)

    def allows(self, needed, branch_id):
        if needed == MEMBER_OR_SUPPORT:
            return True
        if needed == ANY_MEMBER:
            return self.access.membership is not None
        return self.access.has(needed, branch_id)

    def needed_permission(self, request):
        method = "GET" if request.method == "HEAD" else request.method
        return self.required_permissions.get(method)

    def check_permission(self, request, *args, **kwargs):
        needed = self.needed_permission(request)
        if self.allows(needed, EVERYWHERE):
            return
        if self.any_branch and needed in Permission and self.access.branches_with(needed):
            return
        raise PermissionDenied()

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        # DRF turned the error into a normal response, so nothing would undo writes made
        # before it. Roll back the request's transaction.
        transaction.set_rollback(True)
        return response


class BranchAPIView(TenantAPIView):
    """For paths that also contain {branch_id}. The permission is checked at that branch."""

    def check_permission(self, request, *args, **kwargs):
        branch = Branch.objects.filter(id=kwargs["branch_id"]).first()
        if branch is None:
            raise NotFound()
        if not self.access.can_access_branch(branch.id):
            raise PermissionDenied("You do not have access to this branch.")
        needed = self.needed_permission(request)
        if not self.allows(needed, branch.id):
            raise PermissionDenied()
        self.branch = branch
