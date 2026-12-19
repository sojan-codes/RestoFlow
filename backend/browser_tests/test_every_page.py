"""Everyone can use everything their own menu offers."""

import time

import pytest
from playwright.sync_api import expect

from .conftest import COMPUTER, PHONE

# Two frames later, so that charts and plans have noticed the new size.
OVERFLOW = """() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(
  () => done(document.documentElement.scrollWidth - innerWidth))))"""


@pytest.mark.parametrize(
    "person", ["owner", "manager", "waiter", "cashier", "chef", "reception", "platform"]
)
def test_no_menu_entry_asks_for_more_than_one_may(visitor, person):
    page = visitor(f"{person}@demo.test")
    menu = page.get_by_role("navigation", name="Main").first
    expect(menu).to_be_visible()
    expect(menu.get_by_role("link").first).to_be_visible()
    addresses = [link.get_attribute("href") for link in menu.get_by_role("link").all()]
    assert addresses
    found, where = [], ""

    def note(answer):
        if answer.status >= 400 and "/api/" in answer.url:
            found.append(f"{where}: {answer.status} {answer.url.split('/api/')[1]}")

    page.on("response", note)
    for where in addresses:
        page.goto(where, wait_until="networkidle")
        page.locator("[role=status] svg.animate-spin").first.wait_for(state="detached")
        for alert in page.get_by_role("alert").all():
            if text := alert.inner_text().strip():
                found.append(f"{where}: {text}")
        for size in (PHONE, COMPUTER):  # Back to the larger one, for the next page.
            page.set_viewport_size(size)
            wide = page.evaluate(OVERFLOW)
            if wide > 0:
                found.append(f"{where}: {wide} px wider than a screen of {size['width']}")
    assert not found, "\n".join(found)


@pytest.mark.parametrize("view", ["Plan", "3D"])
def test_the_floor_follows_the_window(visitor, home, view):
    """As when someone turns a tablet. A drawing must not hold the page open at its old width."""
    page = visitor("waiter@demo.test")
    page.goto(f"{home}/service")
    page.get_by_text(view, exact=True).click()
    expect(page.locator("canvas").first).to_be_visible()
    for size in (PHONE, COMPUTER, PHONE):
        page.set_viewport_size(size)
        assert page.evaluate(OVERFLOW) <= 0, size
        # Drawn anew a moment later. Not with wait_for_function, which the strict policy refuses.
        until = time.monotonic() + 5
        while (wide := page.locator("canvas").first.bounding_box()["width"]) > size["width"]:
            assert time.monotonic() < until, f"still {wide} px wide at {size}"
            page.wait_for_timeout(50)
