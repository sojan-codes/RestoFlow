import hashlib
import logging
import secrets
from datetime import timedelta

from cryptography.fernet import Fernet
from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound

from apps.access.models import Membership
from apps.access.ownership import active_owners
from apps.access.tasks import send_owner_notice
from apps.audit.log import Action, record
from apps.core.errors import Conflict
from apps.tenancy.context import tenant_context

from .content import build_archive
from .models import DataExport

logger = logging.getLogger(__name__)

AVAILABLE_FOR = timedelta(hours=24)
STUCK_AFTER = timedelta(hours=1)
Status = DataExport.Status


class ExportExpired(APIException):
    status_code = 410
    default_code = "export_expired"
    default_detail = "This export is not available any more. Please ask for a new one."


def storage():
    return storages["private"]


def _record(action, export, *, actor, request=None, **details):
    record(
        action,
        actor=actor,
        request=request,
        source="api" if request else "job",
        target=export,
        restaurant_id=export.restaurant_id,
        **details,
    )


def _discard(export, status):
    """Delete the file and forget its key."""
    if export.file_name:
        storage().delete(export.file_name)
    export.status, export.file_name, export.file_key = status, "", ""
    export.save()


def request_export(*, request, access):
    from .tasks import generate_export

    running = DataExport.objects.select_for_update().filter(status=Status.REQUESTED).first()
    if running:
        if running.created_at > timezone.now() - STUCK_AFTER:
            raise Conflict("An export is already being prepared.", code="export_running")
        _discard(running, Status.FAILED)  # Its job was lost, for example by a restart.
    export = DataExport.objects.create(restaurant=access.restaurant, requested_by=access.membership)
    _record(Action.EXPORT_REQUESTED, export, actor=request.user, request=request)
    generate_export.enqueue(restaurant_id=str(export.restaurant_id), export_id=str(export.id))
    return export


def generate(restaurant_id, export_id):
    """Make the file. Runs in a job, so whether the person is still an owner is checked again."""
    from .tasks import delete_export

    file_name = None
    try:
        with tenant_context(restaurant_id):
            export = (
                DataExport.objects.select_for_update(of=("self",))
                .filter(id=export_id, status=Status.REQUESTED)
                .first()
            )
            if export is None:
                return
            requester = Membership.objects.select_related("user").get(id=export.requested_by_id)
            if not active_owners().filter(id=requester.id).exists():
                _discard(export, Status.FAILED)
                _record(Action.EXPORT_FAILED, export, actor=requester.user, reason="not_an_owner")
                return
            content = build_archive()
            key = Fernet.generate_key()
            file_name = f"exports/{secrets.token_urlsafe(32)}"
            storage().save(file_name, ContentFile(Fernet(key).encrypt(content)))
            export.file_name, export.file_key = file_name, key.decode()
            export.sha256, export.size = hashlib.sha256(content).hexdigest(), len(content)
            export.status, export.expires_at = Status.READY, timezone.now() + AVAILABLE_FOR
            export.save()
            _record(Action.EXPORT_GENERATED, export, actor=requester.user)
            send_owner_notice.enqueue(
                restaurant_id=str(restaurant_id),
                membership_id=str(requester.id),
                notice="export_ready",
            )
            delete_export.using(run_after=export.expires_at).enqueue(
                restaurant_id=str(restaurant_id), export_id=str(export_id)
            )
    except Exception:
        if file_name:
            storage().delete(file_name)
        with tenant_context(restaurant_id):
            export = DataExport.objects.filter(id=export_id, status=Status.REQUESTED).first()
            if export:
                _discard(export, Status.FAILED)
                _record(Action.EXPORT_FAILED, export, actor=None, reason="error")
        raise  # So the job is marked as failed and keeps the error for us.


def download(*, request, access, export_id):
    """Return the content for the person who asked for it, and nobody else."""
    export = DataExport.objects.filter(id=export_id, requested_by=access.membership).first()
    if export is None:
        raise NotFound()
    if export.status != Status.READY or export.expires_at <= timezone.now():
        raise ExportExpired()
    try:
        with storage().open(export.file_name) as file:
            # Also proves that the file is complete and unchanged. Otherwise it raises.
            content = Fernet(export.file_key).decrypt(file.read())
    except FileNotFoundError as error:
        logger.error("Export %s has no file", export.id)
        raise ExportExpired() from error
    _record(Action.EXPORT_DOWNLOADED, export, actor=request.user, request=request)
    return export, content


def expire(restaurant_id, export_id):
    with tenant_context(restaurant_id):
        export = (
            DataExport.objects.select_for_update().filter(id=export_id, status=Status.READY).first()
        )
        if export and export.expires_at <= timezone.now():
            _discard(export, Status.EXPIRED)
            _record(Action.EXPORT_DELETED, export, actor=None)


def delete_forgotten_files():
    """A safety net for housekeeping, in case a delete job was lost."""
    try:
        _, names = storage().listdir("exports")
    except FileNotFoundError:
        return
    oldest = timezone.now() - 2 * AVAILABLE_FOR
    for name in names:
        path = f"exports/{name}"
        if storage().get_created_time(path) < oldest:
            storage().delete(path)
