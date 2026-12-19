"""Codes from an authenticator app (TOTP, RFC 6238), and recovery codes for a lost phone.

Standard library only, apart from the encryption of the stored secret. Any app works, such as
Aegis, Google Authenticator or a password manager.
"""

import base64
import hashlib
import hmac
import re
import secrets
import struct
import time
from urllib.parse import quote, urlencode

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import PermissionDenied

from .models import RecoveryCode, TwoFactor

PERIOD = 30
DIGITS = 6
CODES = 10
ISSUER = "Bhoj"
_SALT = "accounts.two_factor"


class TwoFactorRequired(PermissionDenied):
    default_code = "two_factor_required"
    default_detail = "Set up two-factor sign-in first."


def _cipher():
    # Older keys still open what they closed, so SECRET_KEY can be changed without locking
    # everyone out. See DJANGO_SECRET_KEY_FALLBACKS in docs/DEPLOYMENT.md.
    keys = [settings.SECRET_KEY, *settings.SECRET_KEY_FALLBACKS]
    digests = [hashlib.sha256(f"{_SALT}:{key}".encode()).digest() for key in keys]
    return MultiFernet([Fernet(base64.urlsafe_b64encode(digest)) for digest in digests])


def code_at(secret, step):
    """The code an app shows during one step of 30 seconds."""
    key = base64.b32decode(secret)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def current_step():
    return int(time.time()) // PERIOD


def is_on(user):
    return TwoFactor.objects.filter(user=user, confirmed_at__isnull=False).exists()


def is_missing(user):
    """Whether this person must set it up before using a sensitive area."""
    return settings.REQUIRE_TWO_FACTOR and not is_on(user)


def begin(user):
    """A new secret, which counts only after confirm(). Returns it with its address for a QR."""
    secret = base64.b32encode(secrets.token_bytes(20)).decode()
    TwoFactor.objects.update_or_create(
        user=user,
        confirmed_at=None,
        defaults={"secret": _cipher().encrypt(secret.encode()).decode(), "last_step": 0},
    )
    label = quote(f"{ISSUER}:{user.email}")
    query = urlencode({"secret": secret, "issuer": ISSUER}, quote_via=quote)
    return secret, f"otpauth://totp/{label}?{query}"


def _app_code_is_right(row, code):
    try:
        secret = _cipher().decrypt(row.secret.encode()).decode()
    except InvalidToken:
        return False
    now = current_step()
    for step in (now, now - 1, now + 1):  # Clocks differ a little.
        if hmac.compare_digest(code_at(secret, step), code):
            # One statement, so the same code sent twice at once still works only once.
            rows = TwoFactor.objects.filter(id=row.id, last_step__lt=step)
            return bool(rows.update(last_step=step))
    return False


def _hash(user, code):
    return salted_hmac(f"{_SALT}.{user.pk}", code, algorithm="sha256").hexdigest()


def _clean(code):
    return re.sub(r"[\s-]", "", code).lower()


def confirm(user, code):
    """Switch it on with a first code. Returns the recovery codes, or None if it was wrong."""
    code = _clean(code)
    if not re.fullmatch(r"[0-9]{6}", code):
        return None
    with transaction.atomic():
        row = TwoFactor.objects.select_for_update().filter(user=user, confirmed_at=None).first()
        if row is None or not _app_code_is_right(row, code):
            return None
        TwoFactor.objects.filter(id=row.id).update(confirmed_at=timezone.now())
        return new_recovery_codes(user)


def new_recovery_codes(user):
    """Replace all of them. They are shown once and stored only as a hash."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"  # Without what looks alike.
    codes = [
        "-".join("".join(secrets.choice(alphabet) for _ in range(5)) for _ in range(2))
        for _ in range(CODES)
    ]
    with transaction.atomic():
        RecoveryCode.objects.filter(user=user).delete()
        RecoveryCode.objects.bulk_create(
            RecoveryCode(user=user, code_hash=_hash(user, _clean(code))) for code in codes
        )
    return codes


def check(user, code):
    """Returns "app" or "recovery" for a code that is right, and None otherwise."""
    code = _clean(code)
    row = TwoFactor.objects.filter(user=user, confirmed_at__isnull=False).first()
    if row is None:
        return None
    if re.fullmatch(r"[0-9]{6}", code):
        return "app" if _app_code_is_right(row, code) else None
    used, _ = RecoveryCode.objects.filter(user=user, code_hash=_hash(user, code)).delete()
    return "recovery" if used else None


def switch_off(user):
    with transaction.atomic():
        TwoFactor.objects.filter(user=user).delete()
        RecoveryCode.objects.filter(user=user).delete()
