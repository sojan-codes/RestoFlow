from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import PermissionDenied


class CsrfSessionAuthentication(SessionAuthentication):
    """Session sign-in that checks the CSRF token on every request that can change data.

    DRF's own class checks it only once someone is signed in. That leaves sign-in itself
    open: another site could sign a visitor in to an account the attacker controls.
    """

    def authenticate(self, request):
        self.enforce_csrf(request)  # Does nothing for GET, HEAD and OPTIONS.
        return super().authenticate(request)

    def enforce_csrf(self, request):
        try:
            super().enforce_csrf(request)
        except PermissionDenied as error:
            raise PermissionDenied(str(error.detail), code="csrf_failed") from error

    def authenticate_header(self, request):
        # Any value makes DRF answer 401 instead of 403 when nobody is signed in.
        return "Session"


class CsrfSessionScheme(OpenApiAuthenticationExtension):
    target_class = CsrfSessionAuthentication
    name = "session"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "cookie",
            "name": "sessionid",
            "description": "Requests that change data also need the X-CSRFToken header.",
        }
