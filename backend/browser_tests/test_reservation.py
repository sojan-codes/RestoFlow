"""Asking for a table, and getting an answer."""

import re
from datetime import date, timedelta

from playwright.sync_api import expect


def test_a_guest_reserves_and_the_restaurant_confirms(site, visitor, home):
    guest = visitor("customer@demo.test", phone=True)
    guest.goto("/r/himal-kitchen")
    guest.get_by_role("button", name="Reserve a table").first.click()
    dialog = guest.get_by_role("dialog", name=re.compile("^Reserve a table"))
    dialog.get_by_label("Day").fill((date.today() + timedelta(days=6)).isoformat())
    dialog.get_by_label("How many people").fill("3")
    dialog.get_by_label("Name").fill("Sunita from the browser test")
    dialog.get_by_label("Phone").fill("+977 980 0000000")
    dialog.get_by_role("button", name="Ask for this table").click()
    expect(dialog.get_by_text("Your request is on its way")).to_be_visible()

    # Reservations belong to a branch. The page showed the first one, so look there.
    desk = visitor("owner@demo.test")
    desk.goto(f"{home}/reservations")
    request = desk.get_by_role("listitem").filter(has_text="Sunita from the browser test")
    branches = desk.get_by_label("Branch")
    for name in branches.locator("option").all_inner_texts():
        branches.select_option(label=name)
        expect(desk.get_by_text(name, exact=True).last).to_be_visible()
        desk.wait_for_load_state("networkidle")
        if request.count():
            break
    request.get_by_role("button", name="Confirm").click()
    answer = desk.get_by_role("dialog", name="Confirm the table")
    answer.get_by_label("Message to the guest").fill("See you on the terrace")
    answer.get_by_role("button", name="Confirm").click()
    expect(answer).to_be_hidden()

    site.mailed_link("customer@demo.test", "/my-orders")
    guest.goto("/my-orders")
    expect(guest.get_by_text("See you on the terrace")).to_be_visible()
