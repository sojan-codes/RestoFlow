import uuid

from django.conf import settings
from django.db import models


class PlatformStaff(models.Model):
    """Someone who works for the platform. Gives nothing inside any restaurant."""

    class Role(models.TextChoices):
        OWNER = "owner"
        ADMIN = "admin"
        SUPPORT = "support"

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="platform_staff"
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(role__in=["owner", "admin", "support"]),
                name="platform_staff_role_valid",
            )
        ]

    def __str__(self):
        return f"{self.role} {self.user_id}"


class PlatformStaffPermission(models.Model):
    staff = models.ForeignKey(
        PlatformStaff, on_delete=models.CASCADE, related_name="granted_permissions"
    )
    permission = models.CharField(max_length=60)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["staff", "permission"], name="platform_permission_once")
        ]

    def __str__(self):
        return self.permission
