"""Attempt limits shared by every server process, kept in PostgreSQL."""

import ipaddress
import math

from django.conf import settings
from django.db import connection
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import Throttled

from .models import RateLimit

# One statement, so parallel requests cannot slip past the limit between reading and
# writing. The end time stays fixed, so more attempts never make the wait longer.
_HIT = """
INSERT INTO core_ratelimit AS r (key, count, resets_at)
VALUES (%(key)s, 1, clock_timestamp() + %(window)s)
ON CONFLICT (key) DO UPDATE SET
  count = CASE WHEN r.resets_at <= clock_timestamp() THEN 1 ELSE r.count + 1 END,
  resets_at = CASE WHEN r.resets_at <= clock_timestamp()
                   THEN EXCLUDED.resets_at ELSE r.resets_at END
RETURNING count, EXTRACT(EPOCH FROM resets_at - clock_timestamp())
"""


def _key(name, value):
    return salted_hmac(f"ratelimit.{name}", value, algorithm="sha256").hexdigest()


def hit(name, value, *, limit, window):
    """Count one attempt, and raise a 429 error if it is over the limit.

    Call it before doing the work, and outside a transaction that an error would undo.
    """
    with connection.cursor() as cursor:
        cursor.execute(_HIT, {"key": _key(name, value), "window": window})
        count, seconds = cursor.fetchone()
    if count > limit:
        error = Throttled(wait=max(1, math.ceil(seconds)), detail="Too many attempts.")
        # Lets the caller report each block once, however many attempts follow.
        error.limit_name, error.just_reached = name, count == limit + 1
        raise error


def clear(name, value):
    RateLimit.objects.filter(key=_key(name, value)).delete()


def client_ip(request):
    """The visitor's IP address, as reported by proxies we control, or None.

    Anyone can send an X-Forwarded-For header. Each proxy adds the address it saw to the
    end, so only the last TRUSTED_PROXY_COUNT entries can be believed.
    """
    address = request.META.get("REMOTE_ADDR") or ""
    count = settings.TRUSTED_PROXY_COUNT
    if count:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")
        if len(forwarded) >= count:
            address = forwarded[-count].strip()
    try:
        ip = ipaddress.ip_address(address.split("%")[0])  # Without any IPv6 zone.
    except ValueError:
        return None
    return str(getattr(ip, "ipv4_mapped", None) or ip)


def client_address(request):
    """What to count attempts by."""
    ip = client_ip(request)
    if ip and ":" in ip:
        # One home or server usually controls a whole /64 network.
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return ip or "unknown"
