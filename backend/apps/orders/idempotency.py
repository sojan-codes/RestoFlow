"""Doing something once, even if the request arrives twice.

A phone with a weak connection repeats a request without knowing whether the first one
arrived. The caller chooses a random key, and repeats it. The first answer is stored in the
same transaction as the work, so there is never one without the other.
"""

import hashlib
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.core.errors import Conflict

from .models import IdempotencyKey


def _hash(request):
    content = json.dumps(
        [request.path, request.method, request.data], sort_keys=True, cls=DjangoJSONEncoder
    )
    return hashlib.sha256(content.encode()).hexdigest()


def once(request, restaurant, caller, run):
    """Call run(), which returns a Response, or return what it answered the first time."""
    key = request.headers.get("Idempotency-Key", "")
    if not 8 <= len(key) <= 100:
        raise ValidationError({"Idempotency-Key": ["Send a random key of 8 to 100 characters."]})
    wanted = {"restaurant": restaurant, "caller": caller, "key": key}
    digest = _hash(request)
    try:
        # A second request with the same key waits here until the first one is finished.
        with transaction.atomic():
            row = IdempotencyKey.objects.create(**wanted, request_hash=digest)
    except IntegrityError:
        row = IdempotencyKey.objects.get(**wanted)
        if row.request_hash != digest:
            raise Conflict("This key was used for something else.", code="key_reused") from None
        return Response(row.response, status=row.status)
    response = run()
    row.status, row.response = response.status_code, response.data
    row.save()
    return response
