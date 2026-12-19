"""The site comes up, and everyone lands where they belong."""

import re

import pytest
from playwright.sync_api import expect


def test_the_marketplace_finds_a_dish(visitor):
    page = visitor(phone=True)
    page.goto("/")
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    page.goto("/restaurants?q=momo")
    page.get_by_role("link", name=re.compile("Himal Kitchen")).first.click()
    expect(page.get_by_role("heading", name="Himal Kitchen", level=1)).to_be_visible()


@pytest.mark.parametrize(
    ("person", "address"),
    [
        ("platform@demo.test", r"/platform"),
        ("owner@demo.test", r"/manage/"),
        ("chef@demo.test", r"/manage/"),
        ("partner@demo.test", r"/home"),
        ("customer@demo.test", r"/$"),
    ],
)
def test_signing_in_leads_to_ones_own_place(visitor, person, address):
    expect(visitor(person)).to_have_url(re.compile(address))
