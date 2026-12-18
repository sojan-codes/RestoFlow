"""Base views for every endpoint under /restaurants/{restaurant_id}/.

tests/test_api_defaults.py fails if such a route does not use them, or does not say which
permission each of its methods needs.
"""

from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.views import APIView

from apps.accounts.reauth import check_recent_password
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Restaurant

from .resolver import EVERYWHERE, resolve_access

ANY_MEMBER = "any member"


class TenantAPIView(APIView):
    """Runs the whole request in the restaurant's tenant context, after checking access."""

    # One entry per method: a Permission, or ANY_MEMBER. A method without an entry is
    # refused, even to the owner.
    required_permissions = {}

    # By default the permission must be held at every branch, because the endpoint is about
    # the whole restaurant. Set this to accept it at any branch. The endpoint must then limit
    # what it shows or changes to the branches where access.has() is true.
    any_branch = False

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
        access = resolve_access(request.user)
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
        check_recent_password(request, self.recent_password_for)

    def needed_permission(self, request):
        method = "GET" if request.method == "HEAD" else request.method
        return self.required_permissions.get(method)

    def check_permission(self, request, *args, **kwargs):
        needed = self.needed_permission(request)
        if needed == ANY_MEMBER or self.access.has(needed, EVERYWHERE):
            return
        if self.any_branch and self.access.branches_with(needed):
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
        if needed != ANY_MEMBER and not self.access.has(needed, branch.id):
            raise PermissionDenied()
        self.branch = branch
