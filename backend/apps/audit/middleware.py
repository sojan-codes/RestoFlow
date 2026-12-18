from contextlib import nullcontext
from datetime import timedelta

from django.utils.deprecation import MiddlewareMixin
from rest_framework.exceptions import Throttled

from apps.core import ratelimit
from apps.tenancy.context import tenant_context

from .log import Action, record

# Keeps one account from filling the log by repeating refused requests.
DENIALS_PER_HOUR = 100


class AuditDenialsMiddleware(MiddlewareMixin):
    """Records when a signed-in person is refused something.

    The API's error handler and base views only leave a note on the request. The record is
    written here, after the view has finished, because a refused request is rolled back and
    would take the record with it.
    """

    def process_request(self, request):
        # Kept because DRF replaces request.user with nobody when a CSRF check fails.
        request.signed_in_user = request.user

    def process_response(self, request, response):
        reason = getattr(request, "denial_reason", None)
        if reason and request.signed_in_user.is_authenticated:
            self.record_denial(request, request.signed_in_user, reason)
        return response

    def record_denial(self, request, user, reason):
        try:
            ratelimit.hit(
                "audit.denied",
                str(user.pk),
                limit=DENIALS_PER_HOUR,
                window=timedelta(hours=1),
            )
        except Throttled:
            return
        match = request.resolver_match
        named = match.kwargs.get("restaurant_id")
        # A member refused inside their own restaurant is that restaurant's business.
        # Anyone else trying to get in is the platform's.
        own = getattr(request, "member_of", None)
        with tenant_context(own) if own else nullcontext():
            record(
                Action.ACCESS_DENIED,
                actor=user,
                request=request,
                target=("restaurant", named) if named else None,
                restaurant_id=own,
                reason=str(reason),
                method=request.method,
                route=match.route,  # The pattern, not the address, which could hold a secret.
            )
