"""Moves old audit records out of the database, into files that this server cannot read.

Design and reasons: docs/AUDIT_RETENTION.md. Only the database role rms_archiver can delete
records, and PostgreSQL itself refuses it anything younger than 24 months (migration 0003).
"""

import base64
import gzip
import hashlib
import json
import os
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.utils import timezone

from apps.platform_admin.models import PlatformSettings

from .log import Action, record

ROLE = "rms_archiver"
COLUMNS = ("id", "created_at", "action", "source", "actor_id", "target_type", "target_id")
COLUMNS += ("restaurant_id", "details")  # Without the IP address, which has served its time.
_WRAP = padding.OAEP(padding.MGF1(hashes.SHA256()), hashes.SHA256(), None)


class ArchiveError(RuntimeError):
    """Nothing was deleted."""


# --- files ---------------------------------------------------------------------------------


def pack(rows, public_key):
    """Compress and encrypt rows. Opening them takes the private key, which is kept offline."""
    lines = "\n".join(json.dumps(row, cls=DjangoJSONEncoder) for row in rows)
    key, nonce = AESGCM.generate_key(256), os.urandom(12)
    head = {
        "version": 1,
        "key": base64.b64encode(public_key.encrypt(key, _WRAP)).decode(),
        "nonce": base64.b64encode(nonce).decode(),
    }
    sealed = AESGCM(key).encrypt(nonce, gzip.compress(lines.encode()), None)
    return json.dumps(head).encode() + b"\n" + sealed


def unpack(data, private_key):
    head, _, sealed = data.partition(b"\n")
    head = json.loads(head)
    key = private_key.decrypt(base64.b64decode(head["key"]), _WRAP)
    plain = AESGCM(key).decrypt(base64.b64decode(head["nonce"]), sealed, None)
    return [json.loads(line) for line in gzip.decompress(plain).decode().splitlines()]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_public_key(path):
    return serialization.load_pem_public_key(Path(path).read_bytes())


def manifests(folder):
    return sorted(Path(folder).glob("manifest-*.json"))


def check_chain(folder):
    """Problems with an archive: changed, missing or reordered files. Needs no key."""
    problems, previous = [], ""
    for path in manifests(folder):
        data = path.read_bytes()
        manifest = json.loads(data)
        if manifest["previous"] != previous:
            problems.append(f"{path.name} does not follow the one before it")
        for entry in manifest["files"]:
            file = Path(folder) / entry["name"]
            if not file.exists():
                problems.append(f"{entry['name']} is missing")
            elif digest(file.read_bytes()) != entry["sha256"]:
                problems.append(f"{entry['name']} was changed")
        previous = digest(data)
    return problems


# --- the database --------------------------------------------------------------------------


def _month_after(moment):
    return moment.replace(year=moment.year + moment.month // 12, month=moment.month % 12 + 1)


def _months_back(moment, count):
    months = moment.year * 12 + moment.month - 1 - count
    return moment.replace(year=months // 12, month=months % 12 + 1)


def _as_dict(row):
    entry = dict(zip(COLUMNS, row, strict=True))
    if isinstance(entry["details"], str):
        entry["details"] = json.loads(entry["details"])
    return entry


def next_month(now=None):
    """The oldest whole month that is past the retention period, as (start, end), or None."""
    row = PlatformSettings.objects.first() or PlatformSettings()
    now = (now or timezone.now()).astimezone(UTC)
    this_month = datetime(now.year, now.month, 1, tzinfo=UTC)
    limit = _months_back(this_month, max(24, row.audit_retention_months))
    with connection.cursor() as cursor:
        cursor.execute("SELECT min(created_at) FROM audit_auditlog WHERE created_at < %s", [limit])
        oldest = cursor.fetchone()[0]
    if oldest is None:
        return None
    oldest = oldest.astimezone(UTC)
    start = datetime(oldest.year, oldest.month, 1, tzinfo=UTC)
    return start, _month_after(start)


def archive_month(start, end, folder, public_key):
    """Write one month to files, check them, and only then delete its records."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_user")
        if cursor.fetchone()[0] != ROLE:
            raise ArchiveError(f"Run this with the database role {ROLE}.")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    month = f"{start:%Y-%m}"
    earlier = [path for path in manifests(folder) if path.name < f"manifest-{month}.json"]
    if problems := check_chain(folder):
        raise ArchiveError("The archive is damaged: " + "; ".join(problems))

    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {', '.join(COLUMNS)} FROM audit_auditlog"  # noqa: S608 - fixed names
            " WHERE created_at >= %s AND created_at < %s ORDER BY id",
            [start, end],
        )
        groups = defaultdict(list)
        for row in cursor.fetchall():
            entry = _as_dict(row)
            groups[entry["restaurant_id"]].append(entry)
        files = []
        # One file for the platform and one for each restaurant, so that one restaurant's
        # history can be given to it, or erased, without opening another's.
        for restaurant_id, rows in groups.items():
            name = f"{month}-{restaurant_id or 'platform'}.audit"
            data = pack(rows, public_key)
            (folder / name).write_bytes(data)
            if digest((folder / name).read_bytes()) != digest(data):
                raise ArchiveError(f"{name} was not stored correctly.")
            files.append({"name": name, "records": len(rows), "sha256": digest(data)})
        count = sum(entry["records"] for entry in files)
        manifest = json.dumps(
            {
                "month": month,
                "records": count,
                "files": files,
                "previous": digest(earlier[-1].read_bytes()) if earlier else "",
            },
            indent=2,
        ).encode()
        (folder / f"manifest-{month}.json").write_bytes(manifest)

        cursor.execute(
            "DELETE FROM audit_auditlog WHERE created_at >= %s AND created_at < %s", [start, end]
        )
        if cursor.rowcount != count:
            raise ArchiveError(f"{cursor.rowcount} records instead of {count}. Nothing changed.")
        # The hash in the log itself shows later whether somebody exchanged the whole archive.
        record(
            Action.AUDIT_ARCHIVED,
            actor=None,
            records=str(count),
            through=month,
            manifest=digest(manifest),
        )
    return month, count
