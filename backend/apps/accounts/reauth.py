"""Asking for the password again before something sensitive.

Confirming happens at its own endpoint, not in the sensitive request itself. Requests about a
restaurant are rolled back when they are refused, which would also undo the count of wrong
passwords and so allow unlimited guessing.
"""

import time
from datetime import timedelta

from rest_framework.exceptions import PermissionDenied

from apps.core import ratelimit

VALID_FOR = timedelta(minutes=5)
ATTEMPTS = 5
WINDOW = timedelta(minutes=15)
_KEY = "password_confirmed_at"


class PasswordConfirmationRequired(PermissionDenied):
    default_code = "password_confirmation_required"
    default_detail = "Please confirm your password first."


def confirm_password(request, password):
    """Remember, for a few minutes, that the password was given. Returns False if wrong."""
    user = str(request.user.pk)
    ratelimit.hit("reauth", user, limit=ATTEMPTS, window=WINDOW)
    if not request.user.check_password(password):
        return False
    ratelimit.clear("reauth", user)
    request.session.cycle_key()  # An ID stolen earlier does not gain this.
    request.session[_KEY] = time.time()
    return True


def check_recent_password(request, methods):
    """For base views. HEAD runs the code for GET, so it counts as GET."""
    if ("GET" if request.method == "HEAD" else request.method) in methods:
        require_recent_password(request)


def require_recent_password(request):
    confirmed_at = request.session.get(_KEY, 0)
    if not 0 <= time.time() - confirmed_at <= VALID_FOR.total_seconds():
        raise PasswordConfirmationRequired()
