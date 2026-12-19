"""What guests think: reviews, complaints, and the section that shows them."""

import re

import pytest
from playwright.sync_api import expect

from .test_visit import choose, send, sit_down

CUSTOMER = "customer@demo.test"


@pytest.fixture
def owner(visitor, home):
    """Begins at the other branch than the one where the guest is."""
    page = visitor("owner@demo.test")
    page.goto(f"{home}/reviews")
    assert branch_of(page) == "Patan"
    return page


def branch_of(page):
    return page.get_by_label("Branch").locator("option:checked").inner_text()


def follow_notice(page, title):
    page.get_by_role("button", name=re.compile("^Notices")).click()
    page.get_by_role("link", name=re.compile(title)).first.click()


def newest_visit(page):
    page.goto("/my-orders")
    visits = page.get_by_role("heading", name="Visits").locator("xpath=following-sibling::ul[1]/li")
    return visits.first


def eat(visitor, home, table, *, served=True):
    """A signed-in guest with a phone orders tea at Thamel, and maybe gets it."""
    label, address = table
    guest = visitor(CUSTOMER, phone=True)
    sit_down(guest, address, "Sunita")
    choose(guest, "Masala tea")
    send(guest)
    if served:
        chef, waiter = visitor("chef@demo.test"), visitor("waiter@demo.test")
        chef.goto(f"{home}/kitchen")
        ticket = chef.get_by_role("article").filter(has_text=f"Table {label}")
        ticket.get_by_role("button", name="Start cooking").click()
        ticket.get_by_role("button", name="All ready").click()
        waiter.goto(f"{home}/service")
        waiter.get_by_role("button", name=re.compile(rf"Table {label}\b")).click()
        visit = waiter.get_by_role("dialog", name=f"Table {label}")
        visit.get_by_role("button", name=re.compile("^Serve")).first.click()
        expect(guest.locator("[aria-current=step]")).to_contain_text("Served")
    return guest


def test_a_review_from_the_guest_to_the_public_page_and_back(visitor, owner, home, table):
    guest = eat(visitor, home, table)
    words = "The tea tastes like home"
    newest_visit(guest).get_by_role("button", name="Write a review").click()
    dialog = guest.get_by_role("dialog", name=re.compile("^How was"))
    dialog.get_by_role("radio", name=re.compile("^4 stars")).check(force=True)
    dialog.get_by_label("What did you like, or not?").fill(words)
    dialog.get_by_role("button", name="Send review").click()
    expect(dialog).to_be_hidden()

    # The owner has the list open, at the other branch, and reloads nothing.
    expect(owner.get_by_text(words)).to_be_visible()
    follow_notice(owner, "New review with 4 of 5 stars")
    answer = owner.get_by_role("dialog", name=re.compile("^Review by"))
    expect(answer.get_by_text(words)).to_be_visible()
    assert branch_of(owner) == "Thamel"
    answer.get_by_label("Your reply").fill("Come again soon")
    answer.get_by_role("button", name="Save").click()
    expect(answer).to_be_hidden()

    stranger = visitor(phone=True)
    stranger.goto("/r/himal-kitchen")
    shown = stranger.get_by_role("listitem").filter(has_text=words)
    expect(shown).to_contain_text("Come again soon")
    expect(shown).to_contain_text("Thamel")
    expect(shown.get_by_role("img", name="4 out of 5 stars")).to_be_visible()

    # The author reads the reply, and changes the review instead of writing a second one.
    visit = newest_visit(guest)
    expect(visit.get_by_role("group", name="Your review")).to_contain_text("Come again soon")
    visit.get_by_role("button", name="Change your review").click()
    expect(dialog.get_by_label("What did you like, or not?")).to_have_value(words)
    dialog.get_by_label("What did you like, or not?").fill(f"{words}, every time")
    dialog.get_by_role("button", name="Save your review").click()
    expect(visit).to_contain_text(f"{words}, every time")
    stranger.reload()
    expect(shown).to_have_count(1)
    expect(shown).to_contain_text("every time")

    owner.reload()
    card = owner.get_by_role("listitem").filter(has_text=words)
    card.get_by_role("button", name="Change the reply").click()
    answer.get_by_label("Hide this review").check()
    answer.get_by_role("button", name="Save").click()
    expect(card.get_by_text("Hidden", exact=True)).to_be_visible()
    stranger.reload()
    expect(stranger.get_by_role("heading", name="What guests say")).to_be_visible()
    expect(stranger.get_by_role("listitem").first).to_be_visible()
    expect(shown).to_have_count(0)


def test_a_complaint_until_it_is_resolved(site, visitor, owner, home, table):
    """The food never came, so nothing was served."""
    label, _ = table
    guest = eat(visitor, home, table, served=False)
    words = f"We waited an hour at table {label}"
    visit = newest_visit(guest)
    expect(visit.get_by_role("button", name="Write a review")).to_be_hidden()
    visit.get_by_role("button", name="Something went wrong").click()
    dialog = guest.get_by_role("dialog", name="Something went wrong?")
    dialog.get_by_label("What happened").fill(words)
    dialog.get_by_role("button", name="Send to the restaurant").click()
    mine = guest.get_by_role("listitem").filter(has_text=words)
    expect(mine).to_contain_text("Sent")

    owner.goto(f"{home}/complaints")
    row = owner.get_by_role("button", name=re.compile(words))
    expect(row).to_contain_text(re.compile(rf"Thamel · Table {label} · .* · Order \d+"))
    follow_notice(owner, "A guest has a complaint")
    handling = owner.get_by_role("dialog", name=re.compile("^Complaint of"))
    expect(handling.get_by_text(words)).to_be_visible()
    owner.reload()  # It stays open.
    expect(handling.get_by_text(words)).to_be_visible()
    handling.get_by_label("Status").select_option(label="Being handled")
    handling.get_by_role("button", name="Save").click()
    expect(row).to_contain_text("Being handled")
    guest.reload()
    expect(mine).to_contain_text("They are looking into it")

    row.click()
    handling.get_by_label("Status").select_option(label="Resolved")
    handling.get_by_role("button", name="Save").click()
    expect(handling.get_by_text("Say how it was resolved.")).to_be_visible()
    handling.get_by_label("Your answer").fill("Dinner is on us next time")
    handling.get_by_role("button", name="Save").click()
    expect(row).to_be_hidden()
    owner.get_by_role("button", name="Resolved", exact=True).click()
    expect(row).to_contain_text("Dinner is on us next time")

    guest.reload()
    expect(mine).to_contain_text("Resolved")
    expect(mine).to_contain_text("Dinner is on us next time")
    site.wait_for_mail(CUSTOMER, "Dinner is on us next time")


def test_the_reviews_section_in_the_website_editor(visitor, owner, home):
    stranger = visitor(phone=True)
    stranger.goto("/r/himal-kitchen")
    expect(stranger.get_by_role("heading", name="What guests say")).to_have_count(1)

    owner.goto(f"{home}/website")
    parts = owner.get_by_role("region", name="On the page").get_by_role("list").first
    preview = owner.get_by_role("region", name="Preview, scrollable")
    add = owner.get_by_role("button", name=re.compile("^Reviews"), exact=False).last
    expect(parts.locator(":scope > li").first).to_be_visible()
    count = parts.locator(":scope > li").count()

    def publish():
        owner.get_by_role("button", name="Publish").click()
        expect(owner.get_by_text("Not published")).to_be_hidden()

    # It is there already. Pressing the button shows where, instead of adding the same again.
    add.click()
    expect(owner.get_by_label("Headline", exact=True)).to_be_visible()
    expect(parts.locator(":scope > li")).to_have_count(count)
    expect(preview.locator("h2", has_text="What guests say")).to_be_in_viewport()

    owner.get_by_role("button", name="Remove this part").click()
    publish()
    stranger.reload()
    expect(stranger.get_by_role("heading", name="Himal Kitchen", level=1)).to_be_visible()
    expect(stranger.get_by_role("heading", name="Find us")).to_be_visible()
    expect(stranger.get_by_role("heading", name="What guests say")).to_have_count(0)

    # Added again, at the end, with a headline of one's own.
    add.click()
    owner.get_by_label("Headline", exact=True).fill("Loved by our guests")
    expect(preview.locator("h2", has_text="Loved by our guests")).to_be_in_viewport()
    publish()
    owner.reload()  # Saved, and not only on the screen.
    expect(parts.get_by_text("Loved by our guests")).to_be_visible()
    stranger.reload()
    section = stranger.get_by_role("region", name="Loved by our guests")
    expect(section.get_by_role("listitem").first).to_be_visible()
    expect(section.get_by_role("img", name=re.compile("out of 5 stars")).first).to_be_visible()
    # The other parts are still there.
    for name in ("What we are known for", "Momo", "From Mustang to Thamel", "Good to know"):
        expect(stranger.get_by_role("heading", name=name)).to_be_visible()

    parts.get_by_role("button", name="Hide Loved by our guests").click()
    publish()
    stranger.reload()
    expect(stranger.get_by_role("heading", name="Find us")).to_be_visible()
    expect(section).to_have_count(0)
    add.click()  # Shows the hidden one again.
    publish()
    stranger.reload()
    expect(section).to_be_visible()
