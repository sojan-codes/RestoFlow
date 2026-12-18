from django.db import models

from apps.access.models import Membership
from apps.tenancy.models import TenantModel


class Notification(TenantModel):
    """Something one member should know. Deleted some weeks later by housekeeping."""

    membership = models.ForeignKey(
        Membership, on_delete=models.CASCADE, related_name="+", db_constraint=False
    )
    type = models.CharField(max_length=40)
    data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True)

    class Meta(TenantModel.Meta):
        indexes = [models.Index(fields=["membership", "-id"], name="notification_by_member")]
