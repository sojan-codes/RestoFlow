"""Passwords and second factors, as a person handles them."""

import base64
import hashlib
import hmac
import re
import struct
import time

from playwright.sync_api import expect

GATE = "One more step to keep this safe"
CODE = "Code from your authenticator app"


def authenticator(secret):
    """What an authenticator app shows now (RFC 6238)."""
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
    start = digest[-1] & 15
    number = struct.unpack(">I", digest[start : start + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06}"


def confirm_password(page, password):
    """Asked before anything sensitive, unless it was given a few minutes ago."""
    dialog = page.get_by_role("dialog", name="Confirm it is you")
    dialog.get_by_label("Password").fill(password)
    dialog.get_by_role("button").last.click()
    expect(dialog).to_be_hidden()


def set_up_second_factor(place, password):
    """From "I have an app" to the recovery codes, which it returns."""
    page = place if hasattr(place, "keyboard") else place.page
    place.get_by_role("button", name="I have an app").click()
    scan = place.get_by_text("I cannot scan it")
    asked = page.get_by_role("dialog", name="Confirm it is you")
    expect(scan.or_(asked)).to_be_visible()
    if asked.is_visible():
        confirm_password(page, password)
    scan.click()
    secret = place.locator("code").inner_text().replace(" ", "")
    place.get_by_label("2. Type the six digits it shows").fill(authenticator(secret))
    place.get_by_role("button", name="Turn it on").click()
    kept = place.get_by_role("button", name="I have kept them")
    expect(kept).to_be_visible()
    codes = [row for row in place.get_by_role("listitem").all_inner_texts() if row.strip()]
    kept.click()
    return codes


def pass_gate(page, password):
    """Production asks owners and platform staff for a second factor before anything else."""
    expect(page.get_by_role("heading", name=GATE)).to_be_visible()
    codes = set_up_second_factor(page.get_by_role("main"), password)
    expect(page.get_by_role("heading", name=GATE)).to_be_hidden()
    return codes


def sign_in(site, page, email):
    page.goto("/login")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill(site.password)
    page.get_by_role("button", name="Sign in").click()
    codes = site.recovery_codes.get(email)
    if codes:
        page.get_by_label(CODE).fill(codes.pop())
        page.get_by_role("button", name="Sign in").click()
    expect(page).not_to_have_url(re.compile("/login"))
    if site.production and codes is None and email in ("platform@demo.test", "owner@demo.test"):
        site.recovery_codes[email] = pass_gate(page, site.password)
