"""How people come in: restaurants, owners, staff, and back into a locked account."""

import base64
import hashlib
import hmac
import re
import struct
import time

from playwright.sync_api import expect

PASSWORD = "brass-lantern-terrace-7"  # Of accounts that exist for one test run.


def follow(page, link):
    """Open an address from an email. A new page, because only its last part may differ."""
    page.goto("about:blank")
    page.goto(link)


def create_account(site, page, email, name):
    page.goto("/register")
    page.get_by_label("Email").fill(email)
    page.get_by_role("main").get_by_role("button").first.click()
    expect(page.get_by_role("heading", name="Check your email")).to_be_visible()
    follow(page, site.mailed_link(email, "/register/confirm"))
    page.get_by_label("Your name").fill(name)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("main").get_by_role("button").first.click()
    expect(page.get_by_role("heading", name="Your account is ready")).to_be_visible()


def sign_in(page, email, password=PASSWORD):
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill(password)
    page.get_by_role("button", name="Sign in").click()


def confirm_password(page, password=PASSWORD):
    """Asked before anything sensitive, unless it was given a few minutes ago."""
    dialog = page.get_by_role("dialog", name="Confirm it is you")
    dialog.get_by_label("Password").fill(password)
    dialog.get_by_role("button").last.click()
    expect(dialog).to_be_hidden()


def test_a_restaurant_applies_and_hires_a_waiter(site, visitor):
    owner, email = visitor(), "rina@example.test"
    owner.goto("/apply")
    for label, value in {
        "Restaurant name": "Rina's Corner",
        "Your name": "Rina",
        "Email": email,
        "City": "Pokhara",
    }.items():
        owner.get_by_label(label).fill(value)
    owner.get_by_role("button", name="Send application").click()
    expect(owner.get_by_role("heading", name="Check your email")).to_be_visible()
    follow(owner, site.mailed_link(email, "/application"))
    expect(owner.get_by_text("Rina's Corner")).to_be_visible()

    platform = visitor("platform@demo.test")
    platform.goto("/platform/applications")
    row = platform.get_by_role("row").filter(has_text="Rina's Corner")
    row.get_by_role("button").click()
    dialog = platform.get_by_role("dialog", name="Rina's Corner")
    dialog.get_by_role("button", name="Approve…").click()
    dialog.get_by_role("button", name="Create the restaurant").click()
    expect(dialog).to_be_hidden()

    create_account(site, owner, email, "Rina")
    follow(owner, site.mailed_link(email, "/ownership/accept"))
    sign_in(owner, email)
    owner.get_by_role("button", name="Accept ownership").click()
    confirm_password(owner)
    owner.get_by_role("button", name="Open the restaurant").click()
    expect(owner).to_have_url(re.compile("/manage/"))

    waiter = "tek@example.test"
    owner.goto(f"{owner.url.rstrip('/')}/staff")
    owner.get_by_role("button", name="Invite someone").click()
    dialog = owner.get_by_role("dialog", name="Invite someone")
    dialog.get_by_label("Their email").fill(waiter)
    dialog.get_by_label("Role").select_option(label="Waiter")
    dialog.get_by_role("button", name="Send invitation").click()
    expect(dialog).to_be_hidden()

    person = visitor(phone=True)
    create_account(site, person, waiter, "Tek")
    follow(person, site.mailed_link(waiter, "/join"))
    sign_in(person, waiter)
    person.get_by_role("button", name="Join the team").click()
    person.get_by_role("button", name="Open the restaurant").click()
    expect(person).to_have_url(re.compile("/manage/"))
    person.goto(f"{person.url.rstrip('/')}/staff")  # Not for waiters.
    expect(person.get_by_role("button", name="Invite someone")).to_be_hidden()


def authenticator(secret):
    """What an authenticator app shows now (RFC 6238)."""
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
    start = digest[-1] & 15
    number = struct.unpack(">I", digest[start : start + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06}"


def test_two_factor_sign_in_and_a_forgotten_password(site, visitor):
    page, email = visitor(), "mina@example.test"
    create_account(site, page, email, "Mina")
    page.goto("/login")
    sign_in(page, email)
    expect(page).not_to_have_url(re.compile("/login"))
    page.goto("/account")
    page.get_by_role("button", name="Turn on").click()
    dialog = page.get_by_role("dialog", name="Turn on two-factor sign-in")
    dialog.get_by_role("button", name="I have an app").click()
    confirm_password(page)
    dialog.get_by_text("I cannot scan it").click()
    secret = dialog.locator("code").inner_text().replace(" ", "")
    dialog.get_by_label("2. Type the six digits it shows").fill(authenticator(secret))
    dialog.get_by_role("button", name="Turn it on").click()
    recovery = dialog.get_by_role("listitem").first.inner_text()
    dialog.get_by_role("button", name="I have kept them").click()
    expect(page.get_by_role("button", name="Turn off")).to_be_visible()

    changed = "another-brass-lantern-8"
    other = visitor(phone=True)
    other.goto("/forgot-password")
    other.get_by_label("Email").fill(email)
    other.get_by_role("main").get_by_role("button").first.click()
    expect(other.get_by_role("heading", name="Check your email")).to_be_visible()
    follow(other, site.mailed_link(email, "/reset-password"))
    other.get_by_label("New password").fill(changed)
    other.get_by_role("main").get_by_role("button").first.click()
    expect(other.get_by_role("heading", name="Your password has changed")).to_be_visible()

    # The new password alone is not enough, and a recovery code works in place of the phone.
    other.goto("/login")
    sign_in(other, email, changed)
    other.get_by_label("Code from your authenticator app").fill(recovery)
    other.get_by_role("button", name="Sign in").click()
    expect(other).not_to_have_url(re.compile("/login"))
    page.goto("/account")  # The reset signed out every other device.
    expect(page).to_have_url(re.compile("/login"))
