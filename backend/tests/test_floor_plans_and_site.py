"""Floor plans, and the public page a restaurant puts together."""

import uuid
from datetime import timedelta

import pytest
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.tables.models import FloorLayout
from apps.tenancy.context import tenant_context
from apps.website.models import Site, SiteImage
from apps.website.serializers import contrast

from .test_menu_and_tables import at, category, dish, floor, item, owner, photo, public, table
from .test_restaurant_access import Actor, P, code, make_member, make_role

__all__ = ["category", "floor", "item", "owner", "table"]  # Fixtures.


def thing(kind="wall", **changes):
    return {
        "id": str(uuid.uuid4()),
        "kind": kind,
        "x": 300,
        "y": 200,
        "width": 100,
        "depth": 100,
        "rotation": 0,
    } | changes


def plan(*objects, name="Every day", **changes):
    return {"name": name, "width": 1000, "depth": 800, "objects": list(objects)} | changes


@pytest.fixture
def layouts(a, floor):
    return at(a.main, f"floors/{floor}/layouts/")


def table_id(table):
    return table["id"] if isinstance(table, dict) else str(getattr(table, "id", table))


class TestFloorPlans:
    def test_save_and_show(self, a, owner, layouts, table):
        seat = thing("round_table", table_id=table_id(table), rotation=45)
        made = owner.post(layouts, plan(seat, thing("wall")))
        assert made.status_code == 201, made.json()
        assert (made.json()["version"], made.json()["is_active"]) == (1, True)
        [shown] = owner.get(at(a.main, "layouts/")).json()["results"]
        assert shown["objects"][0]["table_id"] == table_id(table)
        assert shown["objects"][0]["rotation"] == 45

    def test_several_layouts_and_one_is_active(self, a, owner, layouts):
        first = owner.post(layouts, plan()).json()
        second = owner.post(layouts, plan(name="Wedding")).json()
        assert second["is_active"] is False
        assert code(owner.post(layouts, plan(name="wedding"))) == "duplicate"
        assert code(owner.post(f"{layouts}{first['id']}/remove/")) == "layout_active"
        assert owner.post(f"{layouts}{second['id']}/activate/").json()["is_active"]
        [active] = owner.get(at(a.main, "layouts/")).json()["results"]
        assert active["id"] == second["id"]
        assert owner.post(f"{layouts}{first['id']}/remove/").status_code == 204

    def test_an_old_version_does_not_overwrite_a_newer_one(self, owner, layouts):
        row = owner.post(layouts, plan()).json()
        path = f"{layouts}{row['id']}/"
        assert owner.put(path, plan(thing()) | {"version": 1}).json()["version"] == 2
        late = owner.put(path, plan() | {"version": 1})
        assert (late.status_code, code(late)) == (409, "version_conflict")
        assert len(owner.get(layouts).json()["results"][0]["objects"]) == 1

    @pytest.mark.parametrize(
        "objects",
        [
            [thing("round_table")],  # A table without its table.
            [thing("wall", table_id=str(uuid.uuid4()))],  # A wall with one.
            [thing("round_table", table_id=str(uuid.uuid4()))],  # One that does not exist.
            [thing(id="same"), thing(id="same")],
            [thing(x=1001)],
            [thing("castle")],
            [thing(width=0)],
            [thing(id="<b>")],
        ],
    )
    def test_nonsense_is_refused(self, owner, layouts, objects):
        assert owner.post(layouts, plan(*objects)).status_code == 400

    def test_a_table_stands_only_once_and_on_its_own_floor(self, a, owner, layouts, table):
        one = {"table_id": table_id(table)}
        twice = plan(thing("round_table", **one), thing("square_table", **one))
        assert owner.post(layouts, twice).status_code == 400
        terrace = owner.post(at(a.main, "floors/"), {"name": "Terrace"}).json()["id"]
        other = at(a.main, f"floors/{terrace}/layouts/")
        assert owner.post(other, plan(thing("round_table", **one))).status_code == 400

    def test_a_floor_of_another_branch_is_not_found(self, a, owner, floor):
        assert owner.post(at(a.second, f"floors/{floor}/layouts/"), plan()).status_code == 404

    def test_a_floor_with_plans_can_still_be_removed(self, a, owner, floor, layouts):
        owner.post(layouts, plan())
        assert owner.post(at(a.main, f"floors/{floor}/remove/")).status_code == 204
        with tenant_context(a.id):
            assert not FloorLayout.objects.exists()

    def test_waiters_look_and_only_editors_change(self, a, owner, layouts):
        row = owner.post(layouts, plan()).json()
        waiter = Actor(a.waiter, a)
        assert waiter.get(at(a.main, "layouts/")).status_code == 200
        assert waiter.post(layouts, plan(name="Mine")).status_code == 403
        assert waiter.post(f"{layouts}{row['id']}/activate/").status_code == 403

    def test_changes_are_in_the_audit_log(self, a, owner, layouts):
        owner.post(layouts, plan())
        with tenant_context(a.id):
            entry = AuditLog.objects.filter(target_type="floorlayout").get()
        assert entry.details["name"] == "Ground, Every day"


def page(version=1, sections=(), **changes):
    return {
        "brand_color": "#7a1f2b",
        "accent_color": "#ffd166",
        "font": "classic",
        "sections": [{"id": "menu", "kind": "menu"}, *sections],
        "version": version,
    } | changes


def upload(owner):
    token = owner.browser.csrf()
    path = f"/api/v1/restaurants/{owner.tenant.id}/site/images/"
    return owner.browser.client.post(path, {"image": photo()}, headers={"X-CSRFToken": token})


class TestWebsite:
    def test_a_page_nobody_changed_shows_the_menu_and_reviews(self, a):
        site = public(a).json()["site"]
        assert [section["kind"] for section in site["sections"]] == ["menu", "reviews"]
        with tenant_context(a.id):
            assert not Site.objects.exists()  # Looking creates nothing.

    def test_saving_publishes(self, a, owner, item):
        picture = upload(owner).json()
        saved = owner.put(
            "site/",
            page(
                sections=[
                    {
                        "id": "story",
                        "kind": "picture",
                        "title": "Our story",
                        "body": "<script>alert(1)</script>",
                        "images": [{"id": picture["id"], "caption": "The kitchen"}],
                    },
                    {"id": "best", "kind": "highlights", "item_ids": [item["id"]]},
                    {"id": "later", "kind": "text", "title": "Secret", "is_visible": False},
                ]
            ),
        )
        assert saved.status_code == 200, saved.json()
        assert saved.json()["version"] == 2
        site = public(a).json()["site"]
        assert (site["brand_color"], site["font"]) == ("#7a1f2b", "classic")
        assert [section["id"] for section in site["sections"]] == ["menu", "story", "best"]
        assert site["sections"][1]["images"][0]["url"] == picture["url"]
        assert site["sections"][2]["item_ids"] == [item["id"]]
        assert "images" not in site  # Other uploads are not announced to the world.

    def test_a_reviews_section_comes_out_as_it_was_put_in(self, a, owner):
        """Added, named, hidden and shown again, and read as a visitor does each time."""
        reviews = {"id": "voices", "kind": "reviews", "title": "Loved by guests"}
        for version, visible in ((1, True), (2, False), (3, True)):
            sections = [reviews | {"is_visible": visible}]
            saved = owner.put("site/", page(sections=sections) | {"version": version})
            assert saved.status_code == 200, saved.json()
            found = [s for s in public(a).json()["site"]["sections"] if s["kind"] == "reviews"]
            assert [s["title"] for s in found] == (["Loved by guests"] if visible else [])

    def test_an_old_version_does_not_overwrite_a_newer_one(self, owner):
        assert owner.put("site/", page()).status_code == 200
        assert code(owner.put("site/", page(font="round"))) == "version_conflict"

    @pytest.mark.parametrize(
        "changes",
        [
            {"brand_color": "#ffee88"},  # White text on it cannot be read.
            {"accent_color": "#222222"},  # Nor dark text on this.
            {"brand_color": "red;} body{display:none"},
            {"font": "comic"},
            {"sections": []},
            {"sections": [{"id": "menu", "kind": "menu", "is_visible": False}]},
            {"sections": [{"id": "x", "kind": "menu"}, {"id": "y", "kind": "menu"}]},
            {"sections": [{"id": "x", "kind": "menu"}, {"id": "x", "kind": "text"}]},
            {"sections": [{"id": "x", "kind": "menu"}, {"id": "y", "kind": "html"}]},
        ],
    )
    def test_nonsense_is_refused(self, owner, changes):
        assert owner.put("site/", page() | changes).status_code == 400

    def test_pictures_and_dishes_of_others_are_left_out(self, a, b, owner, item):
        theirs = upload(Actor(b.owner, b)).json()["id"]
        section = {
            "id": "g",
            "kind": "gallery",
            "images": [{"id": theirs}],
            "item_ids": [item["id"], str(uuid.uuid4())],
        }
        saved = owner.put("site/", page(sections=[section])).json()["sections"][1]
        assert (saved["images"], saved["item_ids"]) == ([], [item["id"]])

    def test_only_with_permission(self, a):
        role = make_role(a, "Editor", [P.SITE_EDIT])
        editor = Actor(make_member(a, "editor", (role, None)).user, a)
        assert editor.put("site/", page()).status_code == 200
        assert Actor(a.waiter, a).get("site/").status_code == 403

    def test_housekeeping_deletes_pictures_nobody_uses(
        self, a, owner, django_capture_on_commit_callbacks
    ):
        kept, unused, fresh = (upload(owner).json()["id"] for _ in range(3))
        owner.put(
            "site/", page(sections=[{"id": "g", "kind": "gallery", "images": [{"id": kept}]}])
        )
        with tenant_context(a.id):
            old = SiteImage.objects.exclude(id=fresh)
            old.update(created_at=timezone.now() - timedelta(days=2))
            path = SiteImage.objects.get(id=unused).path
        with django_capture_on_commit_callbacks(execute=True):
            call_command("housekeeping", verbosity=0)
        with tenant_context(a.id):
            assert {str(i.id) for i in SiteImage.objects.all()} == {kept, fresh}
        assert not default_storage.exists(path)

    def test_contrast(self):
        assert round(contrast("#000000", "#ffffff")) == 21
        assert contrast("#777777", "#777777") == 1


def test_a_dish_used_on_the_page_can_still_be_removed(a, owner, category):
    made = owner.post("menu/items/", dish(category)).json()
    section = {"id": "best", "kind": "highlights", "item_ids": [made["id"]]}
    owner.put("site/", page(sections=[section]))
    assert owner.post(f"menu/items/{made['id']}/remove/").status_code == 204
    assert public(a).status_code == 200
