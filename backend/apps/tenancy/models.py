import datetime
import re
import uuid
import zoneinfo

from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from .context import current_restaurant_id


def validate_timezone(value):
    if value not in zoneinfo.available_timezones():
        raise ValidationError("%(value)s is not a known timezone.", params={"value": value})


class Plan(models.Model):
    """What a restaurant may use on the shared platform. Without a plan there are no limits.

    Not about money: nothing is charged here. The platform decides what each plan includes.
    """

    class Feature(models.TextChoices):
        WEBSITE = "website"
        FLOOR_PLANS = "floor_plans"
        RESERVATIONS = "reservations"
        LOYALTY = "loyalty"
        CHAT = "chat"
        REPORTS = "reports"

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    name = models.CharField(max_length=60, unique=True)
    max_branches = models.PositiveSmallIntegerField(null=True, blank=True)
    max_members = models.PositiveSmallIntegerField(null=True, blank=True)
    features = ArrayField(
        models.CharField(max_length=20, choices=Feature.choices), default=list, blank=True
    )
    # Given to restaurants when they are created.
    is_default = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["is_default"],
                condition=models.Q(is_default=True),
                name="plan_one_default",
            )
        ]

    def __str__(self):
        return self.name


class PlanLimit(PermissionDenied):
    default_code = "plan_limit"
    default_detail = "Your plan does not include this. Ask the platform to change it."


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
    cuisines = ArrayField(models.CharField(max_length=20), default=list, blank=True)
    cover_image = models.CharField(max_length=120, blank=True)
    logo = models.CharField(max_length=120, blank=True)
    plan = models.ForeignKey(
        Plan, on_delete=models.PROTECT, null=True, blank=True, related_name="restaurants"
    )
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

    def features(self):
        return sorted(Plan.Feature.values if self.plan is None else self.plan.features)

    def has_feature(self, feature):
        return self.plan is None or feature in self.plan.features

    def require_feature(self, feature):
        if not self.has_feature(feature):
            raise PlanLimit(code="plan_limit")

    def require_room(self, limit, used):
        """`limit` is max_branches or max_members, and `used` how many there are now."""
        most = getattr(self.plan, limit) if self.plan else None
        if most is not None and used >= most:
            raise PlanLimit(
                f"Your plan allows {most}. Ask the platform to change it.", code="plan_limit"
            )


class TenantManager(models.Manager):
    """Always filters by the current restaurant, and raises when there is none."""

    def get_queryset(self):
        return super().get_queryset().filter(restaurant_id=current_restaurant_id())


class TenantModel(models.Model):
    """Base for every table that holds a restaurant's data.

    A subclass with its own Meta must inherit TenantModel.Meta and extend its constraints.
    Its migration must use EnableTenantIsolation, and AddTenantForeignKey for each link to
    another tenant table. Our makemigrations adds both.
    """

    # PostgreSQL then refuses to change or delete rows. For ledgers and histories.
    append_only = False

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


def is_open(opening_hours, zone, moment=None):
    """Whether a place with these hours is open. The website works it out the same way."""
    local = (moment or timezone.now()).astimezone(zoneinfo.ZoneInfo(zone))
    today, yesterday = DAYS[local.weekday()], DAYS[local.weekday() - 1]
    now = f"{local:%H:%M}"
    for start, end in opening_hours.get(today, []):
        if start <= now and (now < end or end < start):
            return True
    # Last night's opening time may still be running after midnight.
    return any(now < end < start for start, end in opening_hours.get(yesterday, []))


class Branch(TenantModel):
    name = models.CharField(max_length=150)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    # In the branch's own time. An end before the start means after midnight.
    opening_hours = models.JSONField(default=dict, blank=True, validators=[validate_opening_hours])
    # Whether guests with an account can order from anywhere and pick it up.
    accepts_pickup = models.BooleanField(default=False)
    # Where it is, for "near me".
    latitude = models.DecimalField(max_digits=8, decimal_places=5, null=True, blank=True)
    longitude = models.DecimalField(max_digits=8, decimal_places=5, null=True, blank=True)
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

    def is_open(self, moment=None):
        return is_open(self.opening_hours, self.timezone, moment)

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
