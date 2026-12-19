"""Whether everything around the app is running: for people, and for a monitor."""

import logging
import shutil
from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.db import DatabaseError, connection
from django.utils import timezone
from django_tasks_db.models import DBTaskResult

from .models import PlatformSettings

logger = logging.getLogger(__name__)

LATE_JOB = timedelta(minutes=15)
LATE_CLEANUP = timedelta(hours=30)
LEAST_FREE = 0.1  # Of the disk with the files.


def _live_events():
    """Sends a message to itself through Redis. None where there is no Redis to check."""
    if not settings.REDIS_URL:
        return None

    async def there_and_back():
        layer = get_channel_layer()
        name = await layer.new_channel()
        await layer.send(name, {"type": "ping"})
        return (await layer.receive(name))["type"] == "ping"

    try:
        return async_to_sync(there_and_back)()
    except Exception:
        logger.exception("Redis cannot be reached")
        return False


def _free_disk():
    try:
        disk = shutil.disk_usage(settings.MEDIA_ROOT)
    except OSError:
        return None
    return disk.free / disk.total


def status():
    """{"ok": ..., "problems": [...], and the numbers behind them}"""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_database_size(current_database())")
            size = cursor.fetchone()[0]
    except DatabaseError:
        return {"ok": False, "problems": ["The database cannot be reached."]}
    now = timezone.now()
    due = DBTaskResult.objects.filter(status="READY", run_after__lte=now).order_by("run_after")
    oldest = due.first()
    waiting = now - oldest.run_after if oldest else timedelta()
    failed = DBTaskResult.objects.filter(
        status="FAILED", finished_at__gte=now - timedelta(days=1)
    ).count()
    row = PlatformSettings.objects.first()
    cleaned = row.last_housekeeping_at if row else None
    live, free = _live_events(), _free_disk()

    problems = []
    if live is False:
        problems.append("Redis cannot be reached, so screens do not update by themselves.")
    if waiting > LATE_JOB:
        problems.append("Jobs are waiting. Is the worker running?")
    if failed:
        problems.append(f"{failed} jobs failed in the last day. Look into the worker's log.")
    if cleaned is None or now - cleaned > LATE_CLEANUP:
        problems.append("The daily cleanup did not run.")
    if free is not None and free < LEAST_FREE:
        problems.append("The disk is nearly full.")
    return {
        "ok": not problems,
        "problems": problems,
        "database_megabytes": size // 1024**2,
        "live_events": live,
        "jobs_waiting": due.count(),
        "oldest_job_minutes": int(waiting.total_seconds() // 60),
        "failed_jobs": failed,
        "last_housekeeping_at": cleaned,
        "free_disk_percent": None if free is None else round(free * 100),
    }
