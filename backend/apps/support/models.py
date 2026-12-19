from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.utils import timezone

from apps.access.models import Membership
from apps.access.permissions import Permission
from apps.platform_admin.models import PlatformStaff
from apps.tenancy.models import TenantModel


class SupportTicket(TenantModel):
    """A restaurant asking the platform for help.

    Platform staff find tickets of every restaurant through one extra read-only policy
    (migration 0002). Everything else about a ticket is read inside its restaurant's context.
    """

    class Status(models.TextChoices):
        OPEN = "open"  # The platform should answer.
        ANSWERED = "answered"
        CLOSED = "closed"

    subject = models.CharField(max_length=150)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    # Empty when platform staff opened it, for example after a phone call.
    opened_by = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class SupportMessage(TenantModel):
    append_only = True

    ticket = models.ForeignKey(
        SupportTicket, on_delete=models.PROTECT, related_name="messages", db_constraint=False
    )
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    from_platform = models.BooleanField(default=False)
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)


class AccessGrant(TenantModel):
    """Lets one person of the platform look at parts of a restaurant, for some hours.

    Only looking: see apps/support/access.py. Normally an owner approves it. The Platform
    Owner can issue one when no owner can be reached, and then every owner gets an email.
    """

    class Status(models.TextChoices):
        REQUESTED = "requested"
        ACTIVE = "active"
        REFUSED = "refused"
        ENDED = "ended"

    class Area(models.TextChoices):
        ORDERS = "orders"
        BILLS = "bills"
        STOCK = "stock"
        STAFF = "staff"

    # What each area opens. Only permissions for looking belong here.
    OPENS = {
        Area.ORDERS: {Permission.ORDER_VIEW, Permission.KITCHEN_VIEW, Permission.TABLE_VIEW},
        Area.BILLS: {Permission.BILL_VIEW},
        Area.STOCK: {Permission.STOCK_VIEW},
        Area.STAFF: {Permission.STAFF_VIEW},
    }

    ticket = models.ForeignKey(
        SupportTicket, on_delete=models.PROTECT, related_name="grants", db_constraint=False
    )
    staff = models.ForeignKey(PlatformStaff, on_delete=models.PROTECT, related_name="+")
    areas = ArrayField(models.CharField(max_length=20, choices=Area.choices))
    hours = models.PositiveSmallIntegerField()
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED)
    approved_by = models.ForeignKey(
        Membership, on_delete=models.PROTECT, related_name="+", null=True, db_constraint=False
    )
    issued_by_platform = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(hours__range=(1, 72)), name="access_grant_hours_valid"
            ),
            # Also in the database: no access without someone who allowed it, or without an end.
            models.CheckConstraint(
                condition=~models.Q(status="active")
                | (
                    models.Q(expires_at__isnull=False)
                    & (models.Q(approved_by__isnull=False) | models.Q(issued_by_platform=True))
                ),
                name="access_grant_active_valid",
            ),
        ]

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE and self.expires_at > timezone.now()
