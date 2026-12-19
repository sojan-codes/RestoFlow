"""Fixtures for the tests in a real browser. Uses the Chrome that is installed."""

import re

import pytest
from playwright.sync_api import expect, sync_playwright

from .production import ProductionSite, find_caddy, find_redis
from .signing_in import sign_in
from .site import Site

PHONE = {"width": 390, "height": 844}
COMPUTER = {"width": 1440, "height": 900}
# A refused or failed request is written to the console by Chrome itself. Tests that provoke one
# look at what the page says about it.
EXPECTED = re.compile(r"Failed to load resource: the server responded with a status of 4\d\d")

expect.set_options(timeout=10_000)


def pytest_addoption(parser):
    parser.addoption(
        "--production",
        action="store_true",
        help="Put the site together as on a server, with Caddy, Redis and the real roles",
    )


@pytest.fixture(scope="session")
def site(tmp_path_factory, request):
    kind = ProductionSite if request.config.getoption("--production") else Site
    if kind.production and not (find_caddy() and find_redis()):
        pytest.exit("--production needs Caddy and Redis. See production.py.", returncode=2)
    site = kind(tmp_path_factory.mktemp("site"))
    try:
        site.start()
        yield site
    finally:
        site.stop()


@pytest.fixture(scope="session")
def chrome():
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome")
        yield browser
        browser.close()


@pytest.fixture
def visitor(site, chrome):
    """Makes people, each with a browser of their own. Fails if a page reports an error."""
    problems, contexts = [], []

    def make(email=None, *, phone=False):
        context = chrome.new_context(
            base_url=site.address,
            ignore_https_errors=site.production,
            viewport=PHONE if phone else COMPUTER,
            is_mobile=phone,
            has_touch=phone,
            reduced_motion="reduce",
        )
        contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(15_000)

        def note(message):
            if message.type == "error" and not EXPECTED.search(message.text):
                problems.append(f"{page.url}: {message.text[:300]}")

        page.on("console", note)
        page.on("pageerror", lambda error: problems.append(f"{page.url}: {error}"))
        if email:
            sign_in(site, page, email)
        return page

    yield make
    for context in contexts:
        context.close()
    assert not problems, "\n".join(problems)


class Branch:
    """The demo restaurant, seen by its owner through the API. Only to find addresses."""

    def __init__(self, site, page):
        get = lambda path: page.request.get(f"{site.address}/api/v1{path}").json()  # noqa: E731
        restaurant = get("/auth/me/")["restaurants"][0]["id"]
        self.home = f"/manage/{restaurant}"
        branches = get(f"/restaurants/{restaurant}/access/")["branches"]
        # Where the demo staff work.
        branch = next(row["id"] for row in branches if row["name"] == "Thamel")
        tables = f"/restaurants/{restaurant}/branches/{branch}/tables/"
        self.free = iter(
            [
                (row["label"], get(f"{tables}{row['id']}/qr/")["url"])
                for row in get(tables)["results"]
                if not row["is_occupied"]
            ]
        )


@pytest.fixture(scope="session")
def _branch(site, chrome):
    context = chrome.new_context(base_url=site.address, ignore_https_errors=site.production)
    page = context.new_page()
    sign_in(site, page, "owner@demo.test")
    yield Branch(site, page)
    context.close()


@pytest.fixture
def home(_branch):
    """Where the staff pages of the demo restaurant begin."""
    return _branch.home


@pytest.fixture
def table(_branch):
    """(name, address in the QR code) of a table that no other test uses."""
    return next(_branch.free)
