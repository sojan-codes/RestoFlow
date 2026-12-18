from django.db import models

from apps.access.models import Membership
from apps.tenancy.models import TenantModel


class DataExport(TenantModel):
    """One copy of a restaurant's data, made for the owner who asked.

    The file is encrypted with a key that exists only in this row. So the file alone, for
    example in a backup of the disk, is useless, and clearing the key destroys every copy.
    """

    class Status(models.TextChoices):
        REQUESTED = "requested"
        READY = "ready"
        FAILED = "failed"
        EXPIRED = "expired"

    requested_by = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", db_constraint=False
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED)
    file_name = models.CharField(max_length=100, blank=True)
    file_key = models.CharField(max_length=100, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    size = models.PositiveBigIntegerField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["restaurant"],
                condition=models.Q(status="requested"),
                name="export_one_at_a_time",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["requested", "ready", "failed", "expired"]),
                name="export_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(status="ready") | models.Q(file_key="", file_name=""),
                name="export_key_only_while_ready",
            ),
        ]
