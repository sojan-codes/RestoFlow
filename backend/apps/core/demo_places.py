"""Sample floor plans and a website. Part of the seed_demo command."""

from apps.menu.models import MenuItem
from apps.tables.models import DiningTable, Floor, FloorLayout
from apps.website.models import Site, SiteImage

from .demo_data import SITE

CELL, EDGE = 240, 80


def create_plans(restaurant, branch):
    for floor in Floor.objects.filter(branch=branch, layouts=None):
        tables = sorted(
            DiningTable.objects.filter(floor=floor, is_archived=False), key=lambda t: int(t.label)
        )
        width, depth = 3 * CELL + 2 * EDGE, max(-(-len(tables) // 3), 2) * CELL + 2 * EDGE
        things = walls(width, depth)
        for index, table in enumerate(tables):
            small = table.seats <= 2
            things.append(
                {
                    "kind": "round_table" if small else "square_table",
                    "x": EDGE + int(CELL * (index % 3 + 0.5)),
                    "y": EDGE + int(CELL * (index // 3 + 0.5)),
                    "width": 80 if small else max(table.seats * 30, 90),
                    "depth": 80,
                    "table_id": str(table.id),
                }
            )
        if floor.position == 0:
            things.append({"kind": "bar", "x": width - 40, "y": 190, "width": 220, "rotation": 90})
        FloorLayout.objects.create(
            restaurant=restaurant,
            branch=branch,
            floor=floor,
            name="Every day",
            width=width,
            depth=depth,
            is_active=True,
            objects_on_it=[
                {"id": f"t{i}", "depth": 50, "rotation": 0, "table_id": None, "label": ""} | thing
                for i, thing in enumerate(things)
            ],
        )


def walls(width, depth):
    def line(kind, x, y, length, rotation=0):
        return {
            "kind": kind,
            "x": x,
            "y": y,
            "width": length,
            "depth": 15,
            "rotation": rotation,
        }

    return [
        line("wall", width // 2, 8, width),
        line("wall", width // 2, depth - 8, width),
        line("wall", 8, depth // 2, depth, 90),
        line("wall", width - 8, depth // 2, depth, 90),
        line("window", width // 4, 8, 160),
        line("window", width * 3 // 4, 8, 160),
        line("door", width // 2, depth - 8, 100),
        {"kind": "plant", "x": 50, "y": 50, "width": 45, "depth": 45},
        {"kind": "plant", "x": 50, "y": depth - 50, "width": 45, "depth": 45},
    ]


def create_site(restaurant, picture):
    """The page of the main restaurant. The others show what everyone starts with."""
    site = Site.current()
    if site.version > 1:
        return
    image = SiteImage.objects.create(
        restaurant=restaurant, path=picture(SITE["picture"], restaurant)
    )
    dishes = MenuItem.objects.filter(name__in=SITE["dishes"], is_archived=False)
    site.sections = [
        {"is_visible": True, "id": f"s{i}"} | section
        for i, section in enumerate(
            [
                {
                    "kind": "highlights",
                    "title": "What we are known for",
                    "item_ids": [str(dish.id) for dish in dishes],
                },
                {"kind": "menu"},
                {
                    "kind": "picture",
                    "title": SITE["title"],
                    "body": SITE["story"],
                    "images": [{"id": str(image.id), "caption": SITE["caption"]}],
                },
                {"kind": "reviews"},
                {"kind": "reserve", "body": SITE["reserve"]},
                {
                    "kind": "questions",
                    "questions": [{"question": q, "answer": a} for q, a in SITE["questions"]],
                },
                {"kind": "hours"},
            ]
        )
    ]
    site.brand_color, site.accent_color = SITE["colors"]
    site.version += 1
    site.save()
