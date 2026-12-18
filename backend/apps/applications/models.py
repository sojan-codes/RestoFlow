import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


def validate_single_line(value):
    if not value.isprintable():
        raise ValidationError("Use a single line of ordinary text.")


class RestaurantApplication(models.Model):
    """A request to join the platform. It gives access to nothing.

    Reviewers see it only after the applicant has opened the link sent to their email.
    """

    class Status(models.TextChoices):
        UNCONFIRMED = "unconfirmed"
        PENDING = "pending"
        APPROVED = "approved"
        REJECTED = "rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    restaurant_name = models.CharField(max_length=150, validators=[validate_single_line])
    contact_name = models.CharField(max_length=150, validators=[validate_single_line])
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True, validators=[validate_single_line])
    city = models.CharField(max_length=100, validators=[validate_single_line])
    address = models.CharField(max_length=300, blank=True, validators=[validate_single_line])
    message = models.TextField(max_length=1000, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.UNCONFIRMED)
    reason = models.CharField(max_length=500, blank=True)  # Told to the applicant.
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    decided_at = models.DateTimeField(null=True)
    # Not named restaurant_id, because this is a platform record and not the tenant's data.
    created_restaurant = models.UUIDField(null=True, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [models.Index(fields=["status", "-id"], name="application_status")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["unconfirmed", "pending", "rejected"])
                | models.Q(status="approved", created_restaurant__isnull=False),
                name="application_status_valid",
            )
        ]

    def __str__(self):
        return self.restaurant_name
