import uuid

from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models


class Listing(models.Model):
    """A branch as the public marketplace shows it.

    Guests search across every restaurant, which tenant tables rightly make impossible. So
    this is a separate copy, outside row-level security, and it may hold ONLY what a visitor
    of the restaurant's own public page can see anyway. services.refresh() is the only thing
    that writes it, names each field, and runs only for restaurants that chose to be listed.
    """

    id = models.UUIDField(primary_key=True, editable=False)  # The branch's.
    place = models.UUIDField(db_index=True)  # The restaurant's.
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=60)
    branch_name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    address = models.TextField(blank=True)
    latitude = models.DecimalField(max_digits=8, decimal_places=5, null=True)
    longitude = models.DecimalField(max_digits=8, decimal_places=5, null=True)
    cuisines = ArrayField(models.CharField(max_length=20), default=list)
    cover_image = models.CharField(max_length=120, blank=True)
    logo = models.CharField(max_length=120, blank=True)
    currency = models.CharField(max_length=3)
    timezone = models.CharField(max_length=64)
    opening_hours = models.JSONField(default=dict)
    accepts_pickup = models.BooleanField(default=False)
    typical_price = models.DecimalField(max_digits=12, decimal_places=2, null=True)
    recent_orders = models.PositiveIntegerField(default=0)  # In the last 30 days.
    rating = models.DecimalField(max_digits=3, decimal_places=2, null=True)
    review_count = models.PositiveIntegerField(default=0)
    listed_since = models.DateTimeField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            GinIndex(fields=["cuisines"], name="listing_cuisines"),
            models.Index(fields=["city"], name="listing_city"),
        ]

    def __str__(self):
        return f"{self.name}, {self.branch_name}"


class ListedDish(models.Model):
    """A dish guests can find without knowing the restaurant."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="dishes")
    item = models.UUIDField()
    name = models.CharField(max_length=150)
    category = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    image = models.CharField(max_length=120, blank=True)
    recent_orders = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.name
