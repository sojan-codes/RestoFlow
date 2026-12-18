"""Limits password guessing without letting an attacker lock the real person out.

Counting per account alone would let anyone block an account by failing on purpose. So a
browser that signed in before gets a signed cookie and its own separate count.
"""

import secrets
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.core import ratelimit

WINDOW = timedelta(minutes=15)
PER_ACCOUNT = 10
PER_DEVICE = 10
# Higher, because everyone in a restaurant may share one address.
PER_ADDRESS = 100

_SALT = "accounts.device"
_DEVICE_AGE = timedelta(days=180)


def _email_hash(email):
    return salted_hmac(_SALT, email, algorithm="sha256").hexdigest()


def _known_device(request, email):
    """The ID of this browser, if it has signed in to this account before."""
    try:
        owner, device_id = signing.loads(
            request.COOKIES.get(settings.DEVICE_COOKIE_NAME, ""), salt=_SALT, max_age=_DEVICE_AGE
        )
    except signing.BadSignature, TypeError, ValueError:
        return None
    return device_id if constant_time_compare(owner, _email_hash(email)) else None


class LoginLimit:
    """Counts the attempt on creation, before the password is checked."""

    def __init__(self, request, email):
        # The address goes first, so a blocked address cannot use up an account's attempts.
        ratelimit.hit(
            "login.address", ratelimit.client_address(request), limit=PER_ADDRESS, window=WINDOW
        )
        self.email = email
        self.device_id = _known_device(request, email)
        if self.device_id:
            self.counter, limit = ("login.device", self.device_id), PER_DEVICE
        else:
            self.counter, limit = ("login.account", email), PER_ACCOUNT
        ratelimit.hit(*self.counter, limit=limit, window=WINDOW)

    def succeeded(self, response):
        ratelimit.clear(*self.counter)
        response.set_cookie(
            settings.DEVICE_COOKIE_NAME,
            signing.dumps(
                [_email_hash(self.email), self.device_id or secrets.token_urlsafe(16)], salt=_SALT
            ),
            max_age=_DEVICE_AGE,
            secure=settings.SESSION_COOKIE_SECURE,
            httponly=True,
            samesite="Lax",
        )


def forget_account(email):
    ratelimit.clear("login.account", email)
