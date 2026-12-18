"""The public marketplace: finding places and food, and never what is not public."""

import json
from datetime import UTC, datetime

import pytest

from apps.discovery import services
from apps.discovery.models import ListedDish, Listing
from apps.tenancy.context import tenant_context
from apps.tenancy.models import DAYS, Branch, Restaurant, is_open

from .conftest import Browser, run_jobs
from .test_orders import Guest, set_up
from .test_restaurant_access import Actor


def list_it(tenant, **fields):
    with tenant_context(tenant.id):
        Restaurant.objects.filter(id=tenant.id).update(
            **({"is_listed": True, "city": "Kathmandu", "cuisines": ["newari"]} | fields)
        )
    services.refresh(tenant.id)


def found(**query):
    text = "&".join(f"{name}={value}" for name, value in query.items())
    response = Browser().get(f"/discover/?{text}")
    assert response.status_code == 200, response.json()
    return [(r["slug"], r["branch_name"]) for r in response.json()["results"]]


@pytest.fixture
def both(a, b):
    set_up(a), set_up(b)
    list_it(a)
    list_it(b, city="Pokhara", cuisines=["pizza", "italian"])
    return a, b


MAIN_A, MAIN_B = ("restaurant-a", "a main"), ("restaurant-b", "b main")


class TestSearch:
    def test_by_place_food_and_dish(self, both):
        assert len(found()) == 4  # Two branches each.
        assert {slug for slug, _ in found(city="pokhara")} == {"restaurant-b"}
        assert {slug for slug, _ in found(cuisine="newari")} == {"restaurant-a"}
        assert MAIN_B in found(q="pizza pokhara") and MAIN_A not in found(q="pizza")
        assert len(found(q="momo")) == 4
        assert found(q="momo sushi") == []
        assert Browser().get("/discover/?cuisine=martian").status_code == 400

    def test_near_me(self, both):
        a, b = both
        for tenant, place in ((a, (27.71, 85.31)), (b, (28.21, 83.99))):
            with tenant_context(tenant.id):
                Branch.objects.filter(id=tenant.main.id).update(
                    latitude=place[0], longitude=place[1]
                )
            services.refresh(tenant.id)
        near = {"sort": "near", "latitude": 28.2, "longitude": 83.98}
        assert found(**near)[:2] == [MAIN_B, MAIN_A]
        results = Browser().get("/discover/?sort=near&latitude=28.2&longitude=83.98").json()
        assert results["results"][0]["distance_km"] < 2
        assert 140 < results["results"][1]["distance_km"] < 145

    def test_open_now_and_pickup(self, both):
        a, _ = both
        assert found(open_now="true") == found(pickup="true") == []
        with tenant_context(a.id):
            Branch.objects.filter(id=a.main.id).update(
                opening_hours={day: [["00:00", "23:59"]] for day in DAYS}, accepts_pickup=True
            )
        services.refresh(a.id)
        assert found(open_now="true") == found(pickup="true") == [MAIN_A]

    def test_popularity_comes_from_real_orders(self, both):
        _, b = both
        guest = Guest(b)
        guest.add(b.tea, quantity=3)
        guest.order()
        services.refresh(b.id)
        home = Browser().get("/discover/home/").json()
        assert home["popular"][0]["slug"] == "restaurant-b"
        assert home["dishes"][0]["name"] == "Tea"
        assert {"name": "Pokhara", "places": 2} in home["cities"]

    def test_pages(self, both):
        first = Browser().get("/discover/?limit=3").json()
        rest = Browser().get("/discover/?limit=3&offset=3").json()
        assert (len(first["results"]), len(rest["results"]), first["total"]) == (3, 1, 4)


class TestOnlyWhatIsPublic:
    def test_nobody_is_listed_without_having_chosen_it(self, a):
        set_up(a)
        services.refresh(a.id)
        assert not Listing.objects.exists()

    def test_suspension_hides_at_once_even_before_the_job(self, both):
        a, _ = both
        with tenant_context(a.id):
            Restaurant.objects.filter(id=a.id).update(status="suspended")
        assert {slug for slug, _ in found()} == {"restaurant-b"}
        home = Browser().get("/discover/home/").json()
        assert "restaurant-a" not in json.dumps(home)
        services.refresh(a.id)
        assert not Listing.objects.filter(place=a.id).exists()

    def test_closed_branches_and_removed_dishes_disappear(self, both):
        a, _ = both
        owner = Actor(a.owner, a)
        branch = owner.get(f"branches/{a.second.id}/").json()
        owner.put(f"branches/{a.second.id}/", branch | {"is_active": False})
        owner.post(f"menu/items/{a.tea.id}/remove/")
        run_jobs()
        assert found(city="Kathmandu") == [MAIN_A]
        assert not ListedDish.objects.filter(listing__place=a.id, name="Tea").exists()

    def test_answers_name_no_person_and_no_number(self, both):
        a, _ = both
        guest = Guest(a, "Secret Guest")
        guest.add(a.tea)
        guest.order()
        services.refresh(a.id)
        text = json.dumps(
            [Browser().get(path).json() for path in ("/discover/", "/discover/home/")]
        )
        for private in ("Secret Guest", a.owner.email, a.waiter.email, str(a.id), "recent_orders"):
            assert private not in text


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        ((18, 5, 14), False),  # Friday 10:59 in Kathmandu, which is 5:45 ahead.
        ((18, 5, 15), True),
        ((18, 9, 15), False),
        ((18, 18, 0), True),
        ((18, 19, 0), True),  # Saturday 00:45, still Friday's evening.
        ((18, 19, 15), False),
        ((17, 19, 0), False),
    ],
)
def test_opening_hours_agree_with_the_website(moment, expected):
    """The same cases as frontend/src/lib/hours.test.ts."""
    hours = {"fri": [["11:00", "15:00"], ["18:00", "01:00"]]}
    day, hour, minute = moment
    now = datetime(2026, 12, day, hour, minute, tzinfo=UTC)
    assert is_open(hours, "Asia/Kathmandu", now) is expected
