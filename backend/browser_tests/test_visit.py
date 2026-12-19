"""An evening at a table: ordering, cooking, serving, paying, leaving."""

import re

from playwright.sync_api import expect

STEP = "[aria-current=step]"


def sit_down(page, address, name):
    page.goto(address)
    page.get_by_label("What should we call you?").fill(name)
    page.get_by_role("button", name="See the menu and order").click()
    expect(page).to_have_url(re.compile(r"/visit$"))


def choose(page, dish, option=None):
    page.get_by_role("button", name=re.compile(f"^{dish}")).first.click()
    sheet = page.get_by_role("dialog", name=dish)
    if option:
        sheet.get_by_role("radio", name=option).check()
    sheet.get_by_role("button", name="Add to the order").click()
    expect(sheet).to_be_hidden()


def send(page):
    """On a phone the order opens from the bar at the bottom."""
    page.get_by_role("button", name=re.compile(r"^\d+ dish")).click()
    page.get_by_role("button", name="Send to the kitchen").click()
    expect(page.get_by_role("heading", name=re.compile(r"^Order \d+"))).to_be_visible()


def open_table(page, label):
    page.get_by_role("button", name=re.compile(rf"Table {label}\b")).click()
    return page.get_by_role("dialog", name=f"Table {label}")


def test_from_the_code_on_the_table_to_the_receipt(visitor, home, table):
    label, address = table
    guest = visitor(phone=True)
    chef, waiter = visitor("chef@demo.test"), visitor("waiter@demo.test")
    chef.goto(f"{home}/kitchen")
    waiter.goto(f"{home}/service")
    expect(chef.get_by_role("heading", name=re.compile("^Kitchen"))).to_be_visible()

    sit_down(guest, address, "Asha")
    choose(guest, "Buff momo", "Fried")
    send(guest)

    # Nobody reloads a page from here on: every step reaches the others by itself.
    ticket = chef.get_by_role("article").filter(has_text=f"Table {label}")
    expect(ticket).to_contain_text("1 × Buff momo")
    expect(ticket).to_contain_text("Fried")
    ticket.get_by_role("button", name="Start cooking").click()
    expect(guest.locator(STEP)).to_contain_text("Cooking")
    ticket.get_by_role("button", name="All ready").click()
    expect(guest.locator(STEP)).to_contain_text("Ready")

    visit = open_table(waiter, label)
    visit.get_by_role("button", name=re.compile("^Serve")).first.click()
    expect(guest.locator(STEP)).to_contain_text("Served")

    cashier = visitor("cashier@demo.test")
    cashier.goto(f"{home}/service")
    visit = open_table(cashier, label)
    visit.get_by_role("button", name="Bill and payment").click()
    visit.get_by_role("button", name="One bill for everything").click()
    visit.get_by_label("Cash handed over").fill("500")
    expect(visit.get_by_text("Change")).to_contain_text("238.97")  # 210 and the charges.
    visit.get_by_role("button", name=re.compile("^Record")).click()
    expect(visit.get_by_text("Paid", exact=True)).to_be_visible()

    guest.get_by_role("button", name="Pay", exact=True).click()
    expect(guest.get_by_text("All paid. Thank you!")).to_be_visible()
    guest.get_by_role("link", name="Receipt").click()
    expect(guest.get_by_text("Buff momo")).to_be_visible()
    guest.go_back()

    cashier.close()
    visit = waiter.get_by_role("dialog", name=f"Table {label}")  # Still open there.
    visit.get_by_role("button", name="Guests left").click()
    expect(guest.get_by_text("Thank you for your visit")).to_be_visible()


def test_friends_share_one_order_and_pay_in_the_demo(visitor, table):
    _, address = table
    asha, bina = visitor(phone=True), visitor(phone=True)
    sit_down(asha, address, "Asha")
    sit_down(bina, address, "Bina")
    choose(asha, "Masala tea")
    choose(bina, "Aloo sadeko")
    bina.get_by_role("button", name=re.compile("^2 dishes")).click()
    expect(bina.get_by_role("dialog").get_by_text("Chosen by Asha")).to_be_visible()
    bina.get_by_role("dialog").get_by_role("button", name="Send to the kitchen").click()
    expect(asha.get_by_role("button", name="Orders (1)")).to_be_visible()

    asha.get_by_role("button", name="Pay", exact=True).click()
    asha.get_by_role("button", name="Bill for the whole table").click()
    asha.get_by_role("button", name=re.compile("^Try paying")).click()
    expect(asha.get_by_role("heading", name="Demo payment, no real money")).to_be_visible()
    asha.get_by_role("button", name="Pretend to pay").click()
    asha.get_by_role("link", name="Back to the restaurant").click()
    expect(asha.get_by_role("heading", name="The demo payment went through")).to_be_visible()
    bina.get_by_role("button", name="Pay", exact=True).click()
    expect(bina.get_by_text("All paid. Thank you!")).to_be_visible()


def test_a_guest_changes_a_dish_until_the_kitchen_starts(visitor, home, table):
    label, address = table
    guest, chef = visitor(phone=True), visitor("chef@demo.test")
    chef.goto(f"{home}/kitchen")
    sit_down(guest, address, "Asha")
    choose(guest, "Sel roti")
    send(guest)
    ticket = chef.get_by_role("article").filter(has_text=f"Table {label}")
    expect(ticket).to_contain_text("1 × Sel roti")
    guest.get_by_role("button", name="Change Sel roti").click()
    dialog = guest.get_by_role("dialog", name="Sel roti")
    dialog.get_by_label("A wish for the kitchen").fill("Extra crisp")
    dialog.get_by_role("button", name="Save").click()
    expect(ticket).to_contain_text("Extra crisp")
    ticket.get_by_role("button", name="Start cooking").click()
    expect(guest.get_by_role("button", name="Change Sel roti")).to_be_hidden()
