import io
import uuid

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from PIL import Image

from apps.audit.models import AuditLog
from apps.menu.models import BranchMenuItem, MenuCategory, MenuItem, Option
from apps.tables.models import DiningTable, Floor, TableQr
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Restaurant, validate_opening_hours

from .conftest import Browser
from .test_restaurant_access import Actor, P, code, make_member, make_role


@pytest.fixture
def owner(a):
    return Actor(a.owner, a)


@pytest.fixture
def category(owner):
    return owner.post("menu/categories/", {"name": "Momo"}).json()["id"]


SIZES = {
    "name": "Size",
    "min_choices": 1,
    "max_choices": 1,
    "options": [{"name": "Full"}, {"name": "Half", "price_change": "-60.00"}],
}


def dish(category, **changes):
    return {
        "category_id": category,
        "name": "Chicken momo",
        "price": "220.00",
        "option_groups": [SIZES],
    } | changes


@pytest.fixture
def item(owner, category):
    response = owner.post("menu/items/", dish(category))
    assert response.status_code == 201, response.json()
    return response.json()


def at(branch, path):
    return f"branches/{branch.id}/{path}"


def public(tenant, path=""):
    return Browser().get(f"/public/{tenant.restaurant.slug}/{path}")


def public_menu(tenant, branch):
    return public(tenant, f"menu/?branch={branch.id}")


def photo(kind="JPEG", size=(2000, 1000), **save):
    buffer = io.BytesIO()
    Image.new("RGB", size, "red").save(buffer, kind, **save)
    return SimpleUploadedFile("photo.jpg", buffer.getvalue(), "image/jpeg")


def upload(actor, item, file):
    return actor.browser.client.post(
        f"/api/v1{actor.base}/menu/items/{item['id']}/image/",
        {"image": file},
        headers={"X-CSRFToken": actor.browser.csrf()},
    )


class TestMenu:
    def test_from_category_to_the_guests_phone(self, a, owner, category, item):
        menu = public_menu(a, a.main).json()
        assert [c["name"] for c in menu["categories"]] == ["Momo"]
        [offer] = menu["items"]
        assert (offer["name"], offer["price"], offer["is_available"]) == (
            "Chicken momo",
            "220.00",
            True,
        )
        assert [o["name"] for o in offer["option_groups"][0]["options"]] == ["Full", "Half"]
        assert "price_override" not in offer

    def test_options_keep_their_identity_when_edited(self, a, owner, category, item):
        [group] = item["option_groups"]
        full, half = group["options"]
        changed = group | {"options": [half | {"name": "Half plate"}, {"name": "Family"}]}
        after = owner.put(
            f"menu/items/{item['id']}/", dish(category, option_groups=[changed])
        ).json()
        options = after["option_groups"][0]["options"]
        assert [o["name"] for o in options] == ["Half plate", "Family"]
        assert after["option_groups"][0]["id"] == group["id"]
        assert options[0]["id"] == half["id"]
        with tenant_context(a.id):
            assert not Option.objects.filter(id=full["id"]).exists()

    @pytest.mark.parametrize(
        ("change", "field"),
        [
            ({"price": "-1"}, "price"),
            ({"price": "1.005"}, "price"),
            ({"category_id": str(uuid.uuid7())}, "category_id"),
            ({"option_groups": [SIZES | {"min_choices": 2}]}, "option_groups.0.non_field_errors"),
            ({"option_groups": [SIZES | {"options": []}]}, "option_groups.0.options"),
            (
                {"option_groups": [SIZES | {"min_choices": 3, "max_choices": 3}]},
                "option_groups.0.non_field_errors",
            ),
            ({"price": "50.00"}, "option_groups"),  # Half would cost less than nothing.
        ],
    )
    def test_invalid_dishes(self, owner, category, change, field):
        response = owner.post("menu/items/", dish(category, **change))
        assert response.status_code == 400
        assert any(name.startswith(field) for name in response.json()["error"]["fields"])

    def test_names_are_unique_until_removed(self, owner, category, item):
        again = owner.post("menu/items/", dish(category, name="chicken MOMO"))
        assert (again.status_code, code(again)) == (409, "duplicate")
        assert owner.post(f"menu/items/{item['id']}/remove/").status_code == 204
        assert owner.post("menu/items/", dish(category)).status_code == 201

    def test_category_in_use_stays(self, owner, category, item):
        assert code(owner.post(f"menu/categories/{category}/remove/")) == "in_use"
        owner.post(f"menu/items/{item['id']}/remove/")
        assert owner.post(f"menu/categories/{category}/remove/").status_code == 204
        assert owner.get("menu/categories/").json()["results"] == []

    def test_order_of_categories(self, owner, category):
        drinks = owner.post("menu/categories/", {"name": "Drinks", "position": 5}).json()["id"]
        listed = owner.post("menu/categories/order/", {"ids": [drinks, category]}).json()
        assert [c["name"] for c in listed["results"]] == ["Drinks", "Momo"]

    def test_another_restaurants_records_cannot_be_used(self, a, b, owner, category, item):
        other = Actor(b.owner, b)
        assert other.post("menu/items/", dish(category)).status_code == 400
        for path in (f"menu/items/{item['id']}/remove/", f"menu/categories/{category}/remove/"):
            assert other.post(path).status_code == 404
        foreign = other.post("menu/categories/", {"name": "Theirs"}).json()["id"]
        with pytest.raises(IntegrityError), tenant_context(a.id):
            MenuItem.objects.create(restaurant=a.restaurant, category_id=foreign, name="x", price=1)

    def test_price_changes_are_recorded(self, a, owner, category, item):
        owner.put(
            f"menu/items/{item['id']}/",
            dish(category, price="250.00", option_groups=item["option_groups"]),
        )
        with tenant_context(a.id):
            entry = AuditLog.objects.get(action="record.changed")
        assert entry.details["changes"] == ["price: 220.00 to 250.00"]
        assert entry.details["fields"] == ["price"]


class TestBranchMenu:
    def test_sold_out_concerns_one_branch(self, a, owner, item):
        role = make_role(a, "Cook", [P.MENU_AVAILABILITY])
        cook = Actor(make_member(a, "cook", (role, a.main)).user, a)
        path = f"menu/items/{item['id']}/availability/"
        assert cook.post(at(a.main, path), {"is_available": False}).status_code == 200
        assert cook.post(at(a.second, path), {"is_available": False}).status_code == 403
        assert public_menu(a, a.main).json()["items"][0]["is_available"] is False
        assert public_menu(a, a.second).json()["items"][0]["is_available"] is True
        # Selling out must not give the power to set prices.
        price = at(a.main, f"menu/items/{item['id']}/price/")
        assert cook.post(price, {"price_override": "1.00"}).status_code == 403

    def test_a_branch_can_have_its_own_price(self, a, owner, item):
        path = at(a.main, f"menu/items/{item['id']}/price/")
        assert owner.post(path, {"price_override": "240.00"}).json()["menu_price"] == "220.00"
        assert public_menu(a, a.main).json()["items"][0]["price"] == "240.00"
        assert public_menu(a, a.second).json()["items"][0]["price"] == "220.00"
        owner.post(path, {"price_override": None})
        assert public_menu(a, a.main).json()["items"][0]["price"] == "220.00"


class TestPictures:
    def test_is_drawn_anew_and_replaces_the_old_one(
        self, a, owner, item, django_capture_on_commit_callbacks
    ):
        exif = Image.Exif()
        exif[0x010E] = "taken at home"
        first = upload(owner, item, photo(exif=exif))
        assert first.status_code == 200
        with tenant_context(a.id):
            path = MenuItem.objects.get(id=item["id"]).image
        assert path.startswith(f"{a.id}/") and first.json()["image"] == f"/media/{path}"
        data = default_storage.open(path).read()
        assert b"taken at home" not in data
        with Image.open(io.BytesIO(data)) as saved:
            assert (saved.format, saved.size) == ("WEBP", (1400, 700))
        with django_capture_on_commit_callbacks(execute=True):
            upload(owner, item, photo("PNG"))
        assert not default_storage.exists(path)

    @pytest.mark.parametrize(
        "file",
        [
            SimpleUploadedFile("x.jpg", b"<script>alert(1)</script>", "image/jpeg"),
            SimpleUploadedFile("x.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>"),
            SimpleUploadedFile("x.jpg", b"0" * (8 * 1024 * 1024 + 1), "image/jpeg"),
        ],
    )
    def test_anything_else_is_refused(self, owner, item, file):
        assert upload(owner, item, file).status_code == 400

    def test_other_formats_are_refused_even_if_readable(self, owner, item):
        assert upload(owner, item, photo("GIF")).status_code == 400


@pytest.fixture
def floor(a, owner):
    return owner.post(at(a.main, "floors/"), {"name": "Ground"}).json()["id"]


@pytest.fixture
def table(a, owner, floor):
    data = {"label": "T1", "seats": 4, "floor_id": floor}
    return owner.post(at(a.main, "tables/"), data).json()


def token_of(tenant):
    with tenant_context(tenant.id):
        return TableQr.objects.get(revoked_at=None).token


class TestTables:
    def test_scanning_the_code_leads_to_the_branch(self, a, b, owner, table):
        url = owner.get(at(a.main, f"tables/{table['id']}/qr/")).json()["url"]
        token = token_of(a)
        assert url == f"http://localhost:5173/r/restaurant-a/t/{token}"
        found = public(a, f"tables/{token}/").json()
        assert found == {"label": "T1", "branch_id": str(a.main.id), "branch_name": "a main"}
        assert public(b, f"tables/{token}/").status_code == 404

    def test_a_replaced_code_stops_working(self, a, owner, table):
        path = at(a.main, f"tables/{table['id']}/qr/")
        old_url = owner.get(path).json()["url"]
        assert owner.get(path).json()["url"] == old_url
        old = token_of(a)
        assert owner.post(path).json()["url"] != old_url
        assert public(a, f"tables/{old}/").status_code == 404
        assert public(a, f"tables/{token_of(a)}/").status_code == 200

    def test_the_code_holds_the_address_from_the_settings(self, a, owner, table, settings):
        settings.FRONTEND_URL = "http://192.168.1.20:5173"
        url = owner.get(at(a.main, f"tables/{table['id']}/qr/")).json()["url"]
        assert url.startswith(f"http://192.168.1.20:5173/r/{a.restaurant.slug}/t/")

    def test_codes_of_removed_tables_and_closed_branches_stop_working(self, a, owner, table):
        owner.get(at(a.main, f"tables/{table['id']}/qr/"))
        token = token_of(a)
        with tenant_context(a.id):
            Branch.objects.filter(id=a.main.id).update(is_active=False)
        assert public(a, f"tables/{token}/").status_code == 404
        with tenant_context(a.id):
            Branch.objects.filter(id=a.main.id).update(is_active=True)
        assert owner.post(at(a.main, f"tables/{table['id']}/remove/")).status_code == 204
        assert public(a, f"tables/{token}/").status_code == 404

    def test_a_table_stays_within_its_branch(self, a, owner, floor, table):
        wrong = {"label": "T2", "seats": 2, "floor_id": floor}
        assert owner.post(at(a.second, "tables/"), wrong).status_code == 400
        assert owner.put(at(a.second, f"tables/{table['id']}/"), wrong).status_code == 404
        with pytest.raises(IntegrityError), tenant_context(a.id):
            DiningTable.objects.create(
                restaurant=a.restaurant, branch=a.second, floor_id=floor, label="T3"
            )

    def test_labels_are_unique_per_branch(self, a, owner, floor, table):
        same = {"label": "t1", "seats": 2, "floor_id": floor}
        assert code(owner.post(at(a.main, "tables/"), same)) == "duplicate"
        other = owner.post(at(a.second, "floors/"), {"name": "Ground"}).json()["id"]
        assert owner.post(at(a.second, "tables/"), same | {"floor_id": other}).status_code == 201

    def test_a_floor_with_tables_stays(self, a, owner, floor, table):
        assert code(owner.post(at(a.main, f"floors/{floor}/remove/"))) == "in_use"
        with tenant_context(a.id):
            assert Floor.objects.count() == 1

    def test_waiters_mark_tables_but_do_not_set_them_up(self, a, table):
        waiter = Actor(a.waiter, a)
        path = at(a.main, f"tables/{table['id']}/")
        cleaned = waiter.post(f"{path}cleaning/", {"cleaning_status": "needed"})
        assert cleaned.json()["cleaning_status"] == "needed"
        assert waiter.post(f"{path}cleaning/", {"cleaning_status": "burnt"}).status_code == 400
        assert waiter.get(f"{path}qr/").status_code == 403
        assert waiter.post(at(a.main, "tables/"), {}).status_code == 403


class TestBranchesAndSettings:
    def test_owner_adds_and_closes_a_branch(self, a, owner):
        hours = {"mon": [["10:00", "14:00"], ["18:00", "01:00"]]}
        added = owner.post("branches/", {"name": "Third", "opening_hours": hours})
        assert added.status_code == 201
        branch = added.json()
        assert branch["opening_hours"] == hours
        assert "Third" in {b["name"] for b in public(a).json()["branches"]}
        assert code(owner.post("branches/", {"name": "Third"})) == "duplicate"
        closed = owner.put(f"branches/{branch['id']}/", branch | {"is_active": False})
        assert closed.json()["is_active"] is False
        assert "Third" not in {b["name"] for b in public(a).json()["branches"]}
        assert public(a, f"menu/?branch={branch['id']}").status_code == 404

    def test_managers_cannot(self, a):
        head = Actor(a.head_manager, a)
        assert head.post("branches/", {"name": "Mine"}).status_code == 403
        assert head.get("settings/").status_code == 403

    @pytest.mark.parametrize(
        "hours",
        [
            [],
            {"monday": []},
            {"mon": "10-12"},
            {"mon": [["10:00"]]},
            {"mon": [["25:00", "26:00"]]},
            {"mon": [["10:00", "10:00"]]},
            {"mon": [[10, 12]]},
        ],
    )
    def test_invalid_hours(self, owner, hours):
        assert owner.post("branches/", {"name": "X", "opening_hours": hours}).status_code == 400

    def test_valid_hours(self):
        validate_opening_hours({"mon": [], "sun": [["09:00", "23:30"]]})

    def test_settings_and_the_public_list(self, a, b, owner):
        def listed(query=""):
            return [r["slug"] for r in Browser().get(f"/public/?q={query}").json()["results"]]

        assert listed() == []  # Nobody is listed without having chosen it.
        settings = owner.get("settings/").json()
        data = settings | {
            "is_listed": True,
            "city": "Kathmandu",
            "cuisines": ["newari"],
            "description": "Since 1982.",
        }
        assert owner.put("settings/", data).json() == data
        assert listed() == listed("newari kath") == ["restaurant-a"]
        assert listed("pokhara") == []
        page = public(a).json()
        assert page["profile"]["description"] == "Since 1982."
        with tenant_context(a.id):
            Restaurant.objects.filter(id=a.id).update(status="suspended")
        assert listed() == []
        assert public(a).status_code == 404

    def test_a_restaurant_keeps_its_web_address(self, owner):
        settings = owner.get("settings/").json()
        owner.put("settings/", settings | {"slug": "other"})
        assert owner.get("").json()["slug"] == "restaurant-a"


def test_records_of_branches_cannot_mix_in_the_database(a, owner, item, floor, table):
    with tenant_context(a.id):
        BranchMenuItem.objects.create(
            restaurant=a.restaurant, branch=a.main, item_id=item["id"], is_available=False
        )
        code_row = TableQr.for_table(DiningTable.objects.get())
        with pytest.raises(IntegrityError), transaction.atomic():
            TableQr.objects.filter(id=code_row.id).update(branch=a.second)
        assert MenuCategory.objects.count() == 1
