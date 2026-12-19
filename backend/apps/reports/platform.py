"""Figures about the platform as a whole, without anyone seeing into a restaurant."""

from collections import Counter
from datetime import timedelta

from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.accounts.models import User
from apps.applications.models import RestaurantApplication
from apps.engagement.models import Reservation, Review
from apps.orders.models import Order
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from .models import PlatformDay

FIELDS = ("restaurants", "orders", "guests", "reservations", "reviews")
REACH_BACK = 35  # Days that are counted the first time, or after the job did not run.


def collect(today=None):
    """Count every finished day that is missing, and yesterday again for what came late."""
    today = today or timezone.localdate()
    days = [today - timedelta(days=n) for n in range(1, REACH_BACK + 1)]
    known = set(PlatformDay.objects.filter(day__in=days).values_list("day", flat=True))
    wanted = [day for day in days if day not in known or day == days[0]]
    sums = {day: Counter() for day in wanted}
    for restaurant_id in Restaurant.objects.values_list("id", flat=True):
        with tenant_context(restaurant_id):
            orders = Order.objects.exclude(status=Order.Status.CANCELLED).filter(
                business_day__in=wanted
            )
            counts = orders.values_list("business_day").annotate(
                n=Count("id"), guests=Count("participant__customer", distinct=True)
            )
            for day, count, guests in counts.order_by():
                sums[day].update(restaurants=1, orders=count, guests=guests)
            for key, model in (("reservations", Reservation), ("reviews", Review)):
                rows = (
                    model.objects.annotate(day=TruncDate("created_at"))
                    .filter(day__in=wanted)
                    .values_list("day")
                    .annotate(n=Count("id"))
                )
                for day, count in rows.order_by():
                    sums[day][key] += count
    for day, found in sums.items():
        PlatformDay.objects.update_or_create(
            day=day, defaults={field: found[field] for field in FIELDS}
        )


def report(first, last):
    days = {row.day: row for row in PlatformDay.objects.filter(day__range=(first, last))}
    length = (last - first).days + 1
    earlier = (first - timedelta(days=length), first - timedelta(days=1))

    def total(period):
        rows = PlatformDay.objects.filter(day__range=period)
        return {
            "orders": sum(row.orders for row in rows),
            "reservations": sum(row.reservations for row in rows),
            "reviews": sum(row.reviews for row in rows),
            "new_accounts": User.objects.filter(created_at__date__range=period).count(),
            "new_restaurants": Restaurant.objects.filter(created_at__date__range=period).count(),
            "applications": RestaurantApplication.objects.exclude(status="unconfirmed")
            .filter(created_at__date__range=period)
            .count(),
        }

    status = dict(Restaurant.objects.values_list("status").annotate(n=Count("id")))
    return {
        "first": first,
        "last": last,
        "total": total((first, last)),
        "previous": total(earlier),
        "active_restaurants": status.get("active", 0),
        "suspended_restaurants": status.get("suspended", 0),
        "listed_restaurants": Restaurant.objects.filter(is_listed=True, status="active").count(),
        "waiting_applications": RestaurantApplication.objects.filter(status="pending").count(),
        "accounts": User.objects.filter(is_active=True).count(),
        "days": [
            {
                "day": day,
                "orders": days[day].orders if day in days else None,
                "restaurants": days[day].restaurants if day in days else None,
            }
            for day in (first + timedelta(days=n) for n in range(length))
        ],
    }
