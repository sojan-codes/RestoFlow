import datetime
import re
import uuid
import zoneinfo

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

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
    # For the public list of restaurants. An owner decides whether to be in it.
    is_listed = models.BooleanField(default=False)
    city = models.CharField(max_length=100, blank=True)
    cuisine = models.CharField(max_length=100, blank=True)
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


DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def validate_opening_hours(value):
    """{"mon": [["10:00", "22:00"]], ...}. A day that is missing or empty is closed."""
    if not isinstance(value, dict) or set(value) - set(DAYS):
        raise ValidationError("Use the days mon to sun.")
    for spans in value.values():
        if not isinstance(spans, list) or len(spans) > 4:
            raise ValidationError("Give at most four opening times for a day.")
        for span in spans:
            if not (
                isinstance(span, list)
                and len(span) == 2
                and all(
                    isinstance(t, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in span
                )
                and span[0] != span[1]
            ):
                raise ValidationError("Write times as 09:00, with a different start and end.")


class Branch(TenantModel):
    name = models.CharField(max_length=150)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    # In the branch's own time. An end before the start means after midnight.
    opening_hours = models.JSONField(default=dict, blank=True, validators=[validate_opening_hours])
    # Guests cannot see or use a closed branch. Its records stay.
    is_active = models.BooleanField(default=True)
    # Sales after midnight still belong to the evening before, until this time.
    day_starts_at = models.TimeField(default=datetime.time(4))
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

    def business_day(self, moment=None):
        """The date a sale belongs to."""
        local = (moment or timezone.now()).astimezone(zoneinfo.ZoneInfo(self.timezone))
        offset = datetime.timedelta(
            hours=self.day_starts_at.hour, minutes=self.day_starts_at.minute
        )
        return (local.replace(tzinfo=None) - offset).date()

    def day_bounds(self, first, last=None):
        """The moments at which a business day, or a period of them, starts and ends."""
        zone = zoneinfo.ZoneInfo(self.timezone)
        after = (last or first) + datetime.timedelta(days=1)
        return tuple(
            datetime.datetime.combine(day, self.day_starts_at, zone) for day in (first, after)
        )


class BranchModel(TenantModel):
    """Base for a table whose rows belong to one branch.

    A link to another such table stays within the branch, unless it is named in
    may_cross_branches. PostgreSQL enforces that too, through AddTenantForeignKey.
    """

    may_cross_branches = frozenset()

    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="+", db_constraint=False
    )

    class Meta(TenantModel.Meta):
        abstract = True
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["restaurant", "branch", "id"], name="%(app_label)s_%(class)s_branch_key"
            ),
        ]


class RestaurantProfile(TenantModel):
    """What the restaurant tells its guests about itself. One row, made when first needed."""

    description = models.TextField(max_length=2000, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)

    class Meta(TenantModel.Meta):
        constraints = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["restaurant"], name="restaurant_profile_once"),
        ]

    def __str__(self):
        return f"Profile of {self.restaurant_id}"

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(restaurant_id=current_restaurant_id())[0]
