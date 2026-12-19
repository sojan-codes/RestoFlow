from django.db import models


class PlatformDay(models.Model):
    """How busy the whole platform was on one day. Counts only, and no restaurant is named.

    Nothing may read across restaurants, so a nightly job visits one after the other and adds
    up. Not a tenant table: people of the platform with the right permission can read it.
    """

    day = models.DateField(primary_key=True)
    restaurants = models.PositiveIntegerField()  # That took at least one order.
    orders = models.PositiveIntegerField()
    guests = models.PositiveIntegerField()  # With an account, who ordered.
    reservations = models.PositiveIntegerField()
    reviews = models.PositiveIntegerField()

    def __str__(self):
        return f"{self.day}: {self.orders} orders"
