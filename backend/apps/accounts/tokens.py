"""The secrets sent by email. None of them is stored or logged."""

from uuid import UUID

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from .models import User

_REGISTRATION = "accounts.registration"


def make_registration_token(email):
    """Proves control of an email address. Works until an account for it exists."""
    return signing.dumps(email, salt=_REGISTRATION, compress=False)


def read_registration_token(token):
    """Return the email address, or None if the token is forged or too old."""
    try:
        return signing.loads(token, salt=_REGISTRATION, max_age=settings.REGISTRATION_TIMEOUT)
    except signing.BadSignature:
        return None


def make_reset_token(user):
    """Works once: it is tied to the current password and last sign-in."""
    return (
        f"{urlsafe_base64_encode(force_bytes(user.pk))}.{default_token_generator.make_token(user)}"
    )


def read_reset_token(token):
    """Return the user, locked until the transaction ends, or None."""
    uid, _, secret = token.partition(".")
    try:
        user_id = UUID(urlsafe_base64_decode(uid).decode("ascii"))
    except ValueError:
        return None
    user = User.objects.select_for_update().filter(pk=user_id, is_active=True).first()
    if user is None or not default_token_generator.check_token(user, secret):
        return None
    return user
