import uuid
import zoneinfo

from django.core.exceptions import ValidationError
from django.db import models

from .context import current_restaurant_id


def validate_timezone(value):
    if value not in zoneinfo.available_timezones():
        raise ValidationError("%(value)s is not a known timezone.", params={"value": value})


class Restaurant(models.Model):
    """One tenant.

    Keep only details that may be public here. Any request can read this table, because a
    restaurant must be found before its tenant context can be opened. Anything private
    belongs in a TenantModel. Its own policies allow changes only as that restaurant, and
    never allow deletion.
    """

    class Status(models.TextChoices):
        ACTIVE = "active"
        SUSPENDED = "suspended"

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=60, unique=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    currency = models.CharField(max_length=3, default="NPR")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["active", "suspended"]),
                name="restaurant_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(currency__regex=r"^[A-Z]{3}$"), name="restaurant_currency_code"
            ),
        ]

    def __str__(self):
        return self.name


class TenantManager(models.Manager):
    """Always filters by the current restaurant, and raises when there is none."""

    def get_queryset(self):
        return super().get_queryset().filter(restaurant_id=current_restaurant_id())


class TenantModel(models.Model):
    """Base for every table that holds a restaurant's data.

    A subclass with its own Meta must inherit TenantModel.Meta and extend its constraints.
    Its migration must use EnableTenantIsolation, and AddTenantForeignKey for each link to
    another tenant table.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    restaurant = models.ForeignKey(Restaurant, on_delete=models.PROTECT, related_name="+")

    objects = TenantManager()

    class Meta:
        abstract = True
        constraints = [
            # The target that composite foreign keys refer to.
            models.UniqueConstraint(
                fields=["restaurant", "id"], name="%(app_label)s_%(class)s_tenant_key"
            )
        ]


class Branch(TenantModel):
    name = models.CharField(max_length=150)
    address = models.TextField(blank=True)
    timezone = models.CharField(
        max_length=64, default="Asia/Kathmandu", validators=[validate_timezone]
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["restaurant", "name"], name="branch_name_unique"),
        ]

    def __str__(self):
        return self.name
