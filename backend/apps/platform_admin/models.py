import uuid

from django.conf import settings
from django.db import models


class PlatformSettings(models.Model):
    """A single row, created when first needed."""

    MIN_RETENTION_MONTHS = 24
    MAX_RETENTION_MONTHS = 120

    id = models.SmallIntegerField(primary_key=True, default=1, editable=False)
    # How long audit records stay in the main log. See docs/AUDIT_RETENTION.md.
    audit_retention_months = models.PositiveSmallIntegerField(default=MIN_RETENTION_MONTHS)
    last_housekeeping_at = models.DateTimeField(null=True)  # See system.py.
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="platform_settings_single_row"),
            # Also in the database, so no code path can shorten it below the minimum.
            models.CheckConstraint(
                condition=models.Q(audit_retention_months__gte=24, audit_retention_months__lte=120),
                name="platform_settings_audit_retention",
            ),
        ]

    def __str__(self):
        return "Platform settings"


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
