"""Finding restaurants and dishes across the whole platform."""

import math
from datetime import timedelta
from statistics import median

from django.db import transaction
from django.db.models import Avg, Count, Exists, OuterRef, Q, Sum
from django.db.models.functions import Round
from django.utils import timezone

from apps.engagement.models import Review
from apps.menu.services import offers
from apps.orders.models import Order, OrderItem
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Restaurant, RestaurantProfile, is_open

from .models import ListedDish, Listing

RECENT = timedelta(days=30)
MOST = 500  # How many results are sorted at most.


def refresh(restaurant_id):
    """Write the public copy of one restaurant again, or remove it."""
    with transaction.atomic():
        restaurant = Restaurant.objects.filter(id=restaurant_id).first()
        if (
            restaurant is None
            or restaurant.status != Restaurant.Status.ACTIVE
            or not restaurant.is_listed
        ):
            Listing.objects.filter(place=restaurant_id).delete()
            return
        with tenant_context(restaurant.id):
            profile = RestaurantProfile.objects.first() or RestaurantProfile()
            branches = list(Branch.objects.filter(is_active=True))
            Listing.objects.filter(place=restaurant.id).exclude(
                id__in=[branch.id for branch in branches]
            ).delete()
            for branch in branches:
                _refresh_branch(restaurant, profile, branch)


def _refresh_branch(restaurant, profile, branch):
    since = timezone.now() - RECENT
    menu = list(offers(branch))
    orders = Order.objects.filter(branch=branch, placed_at__gte=since).exclude(status="cancelled")
    sold = dict(
        OrderItem.objects.filter(order__in=orders)
        .exclude(status="cancelled")
        .values_list("item_id")
        .annotate(total=Sum("quantity"))
    )
    ratings = Review.objects.filter(branch=branch).aggregate(
        average=Round(Avg("rating"), 2), count=Count("id")
    )
    listing, _ = Listing.objects.update_or_create(
        id=branch.id,
        defaults={
            "place": restaurant.id,
            "name": restaurant.name,
            "slug": restaurant.slug,
            "branch_name": branch.name,
            "description": profile.description,
            "city": restaurant.city,
            "address": branch.address,
            "latitude": branch.latitude,
            "longitude": branch.longitude,
            "cuisines": restaurant.cuisines,
            "cover_image": restaurant.cover_image,
            "logo": restaurant.logo,
            "currency": restaurant.currency,
            "timezone": branch.timezone,
            "opening_hours": branch.opening_hours,
            "accepts_pickup": branch.accepts_pickup,
            "typical_price": median(o.price for o in menu) if menu else None,
            "recent_orders": orders.count(),
            # Hidden reviews still count, so hiding bad ones does not improve the rating.
            "rating": ratings["average"],
            "review_count": ratings["count"],
            "listed_since": restaurant.created_at,
        },
    )
    listing.dishes.all().delete()
    ListedDish.objects.bulk_create(
        ListedDish(
            listing=listing,
            item=offer.item.id,
            name=offer.item.name,
            category=offer.item.category.name,
            price=offer.price,
            image=offer.item.image,
            recent_orders=sold.get(offer.item.id, 0),
        )
        for offer in menu
    )


def visible():
    """Listings that may be shown at this moment.

    The copy is refreshed by a job, so whether a restaurant is suspended or wants to be
    listed is looked up again, where it is decided.
    """
    allowed = Restaurant.objects.filter(status=Restaurant.Status.ACTIVE, is_listed=True)
    return Listing.objects.filter(place__in=allowed.values("id"))


def distance_km(listing, latitude, longitude):
    if listing.latitude is None or listing.longitude is None:
        return None
    a, b = math.radians(latitude), math.radians(float(listing.latitude))
    across = math.radians(float(listing.longitude) - longitude)
    part = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(across / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(part))


def search(*, q="", city="", cuisine="", open_now=False, pickup=False, sort="popular", near=None):
    """Every word must fit the place, its food or one of its dishes."""
    found = visible()
    for word in q.split()[:6]:
        dish = ListedDish.objects.filter(listing=OuterRef("pk"), name__icontains=word)
        found = found.filter(
            Q(name__icontains=word)
            | Q(city__icontains=word)
            | Q(address__icontains=word)
            | Q(branch_name__icontains=word)
            | Q(cuisines__contains=[word.lower()])
            | Exists(dish)
        )
    if city:
        found = found.filter(city__iexact=city)
    if cuisine:
        found = found.filter(cuisines__contains=[cuisine])
    if pickup:
        found = found.filter(accepts_pickup=True)
    results = list(found.order_by("-recent_orders", "-rating", "-listed_since")[:MOST])
    for listing in results:
        listing.is_open = is_open(listing.opening_hours, listing.timezone)
        listing.distance = distance_km(listing, *near) if near else None
    if open_now:
        results = [listing for listing in results if listing.is_open]
    if sort == "near" and near:
        results.sort(key=lambda x: math.inf if x.distance is None else x.distance)
    elif sort == "new":
        results.sort(key=lambda x: x.listed_since, reverse=True)
    elif sort == "rating":
        results.sort(key=lambda x: (x.rating or 0, x.review_count), reverse=True)
    return results


def popular_dishes(limit):
    """What people order most. Dishes with a picture come first, one per restaurant."""
    dishes = (
        ListedDish.objects.filter(listing__in=visible())
        .select_related("listing")
        .order_by("-recent_orders", "name")[:MOST]
    )
    chosen, places = [], {}
    for dish in sorted(dishes, key=lambda d: (not d.image, -d.recent_orders)):
        if places.get(dish.listing.place, 0) < 3:
            places[dish.listing.place] = places.get(dish.listing.place, 0) + 1
            chosen.append(dish)
    return chosen[:limit]
