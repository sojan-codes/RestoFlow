import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Now


class AppendOnlyError(RuntimeError):
    """Something tried to change or delete an audit record."""


class AuditQuerySet(models.QuerySet):
    """Fails early, with a clear error. PostgreSQL enforces the same rule underneath."""

    def _refuse(self, *args, **kwargs):
        raise AppendOnlyError("The audit log can only be added to.")

    update = delete = bulk_update = update_or_create = _refuse


class AuditLog(models.Model):
    """One event. Add records with apps.audit.log.record(), not directly.

    restaurant_id decides who may see a record. Empty means a platform event: sign-ins and
    the work of platform staff. Otherwise it is an internal event of that restaurant, which
    is visible only in its tenant context and never to platform staff. A platform event
    about a restaurant names it as the target instead.

    There are no foreign keys, so nothing that happens to other rows can touch a record.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    created_at = models.DateTimeField(db_default=Now(), editable=False)
    action = models.CharField(max_length=60)
    source = models.CharField(max_length=10)  # "api", "command" or "job"
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        db_index=False,
        related_name="+",
    )
    target_type = models.CharField(max_length=40, blank=True)
    target_id = models.UUIDField(null=True)
    restaurant_id = models.UUIDField(null=True)
    # Only for platform events, to investigate attacks. Never for a restaurant's own events,
    # where it would tell an owner where their staff were.
    ip = models.GenericIPAddressField(null=True)
    details = models.JSONField(default=dict)

    objects = AuditQuerySet.as_manager()

    class Meta:
        indexes = [
            models.Index(fields=["actor", "-id"], name="audit_actor"),
            models.Index(fields=["target_id", "-id"], name="audit_target"),
            models.Index(fields=["restaurant_id", "-id"], name="audit_restaurant"),
        ]

    def __str__(self):
        return f"{self.action} {self.id}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AppendOnlyError("The audit log can only be added to.")
        super().save(*args, force_insert=True)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError("The audit log can only be added to.")
