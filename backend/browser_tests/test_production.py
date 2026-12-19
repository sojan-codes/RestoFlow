"""What only exists on a server. Runs with --production."""

import json
import re
import urllib.error
import urllib.request

import pytest
from playwright.sync_api import expect


@pytest.fixture(autouse=True)
def _only_in_production(request):
    if not request.config.getoption("--production"):
        pytest.skip("Only with --production")


def refused(call, *args, **headers):
    with pytest.raises(urllib.error.HTTPError) as caught:
        call(*args, **headers)
    return caught.value.code


def test_every_answer_carries_the_security_headers(site):
    wanted = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
    }
    for path in ("/", "/api/v1/health/", "/restaurants"):
        with site.open(site.address + path) as answer:
            headers = answer.headers
        assert {name: headers[name] for name in wanted} == wanted, path
        assert "script-src 'self';" in headers["Content-Security-Policy"], path
        assert len(headers.get_all("Strict-Transport-Security")) == 1, path
        assert headers["Server"] is None, path


def test_plain_http_leads_to_https(site):
    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    opener = urllib.request.build_opener(Stay)
    address = f"http://localhost:{site.ports['plain']}/restaurants"
    with pytest.raises(urllib.error.HTTPError) as caught:
        opener.open(address, timeout=10)
    assert caught.value.code in (301, 308)
    assert caught.value.headers["Location"].startswith("https://localhost")


def test_cookies_stay_with_this_site(visitor):
    page = visitor("customer@demo.test")
    cookies = page.context.cookies()
    names = {cookie["name"] for cookie in cookies}
    assert {"__Host-sessionid", "__Host-csrftoken", "__Host-device"} <= names
    assert all(cookie["secure"] and cookie["httpOnly"] for cookie in cookies), cookies


def test_pictures_come_from_the_proxy(site):
    public = f"{site.address}/api/v1/public/himal-kitchen/"
    with site.open(public) as answer:
        branch = json.load(answer)["branches"][0]["id"]
    with site.open(f"{public}menu/?branch={branch}") as answer:
        picture = next(item["image"] for item in json.load(answer)["items"] if item["image"])
    with site.open(site.address + re.sub(r"^https?://[^/]+", "", picture)) as answer:
        assert answer.headers["Content-Type"].startswith("image/")
        assert "immutable" in answer.headers["Cache-Control"]


def test_private_files_do_not_come_out(site):
    (site.folder / "private").mkdir(exist_ok=True)
    (site.folder / "private" / "export.zip").write_bytes(b"everything about everyone")
    for way in ("..", "%2e%2e", "..%2f.", "..%5c.", "%2e%2e%5c.", "./.."):
        for start in ("/media", "/assets", ""):
            # http.client sends the path as it is, unlike a browser.
            try:
                with site.open(f"{site.address}{start}/{way}/private/export.zip") as answer:
                    assert b"everything" not in answer.read(), (start, way)
            except urllib.error.HTTPError as error:
                assert error.code in (400, 404), (start, way)


def test_the_app_is_not_fooled_by_headers(site):
    # Straight to the app, as if the proxy were missing: it insists on HTTPS.
    health = f"http://127.0.0.1:{site.ports['api']}/api/v1/health/"
    assert refused(site.open, health, Host="evil.test", **{"X-Forwarded-Proto": "https"}) == 400


def test_logs_are_json_and_hold_no_secrets(site, visitor, table):
    _, address = table
    token = address.rsplit("/", 1)[1]
    guest = visitor("customer@demo.test", phone=True)
    guest.goto(address)
    guest.get_by_role("button", name="See the menu and order").click()
    expect(guest).to_have_url(re.compile("/visit$"))
    session = next(c for c in guest.context.cookies() if c["name"] == "__Host-sessionid")["value"]
    secrets = (token, session, site.password)
    for name in ("web", "api", "worker", "scheduler"):
        text = site.log(name).read_text("utf-8", errors="replace")
        assert not [secret for secret in secrets if secret in text], name
    entries = [json.loads(line) for line in site.log("web").read_text("utf-8").splitlines()]
    asked = [entry["request"]["uri"] for entry in entries if "request" in entry]
    assert "/api/v1/public/himal-kitchen/tables/.../" in asked
    for line in site.log("api").read_text("utf-8").splitlines():
        json.loads(line)


def test_an_upload_that_is_too_large_is_refused(visitor):
    page = visitor("customer@demo.test")
    answer = page.request.post("/api/v1/auth/login/", data=b"x" * 11_000_000)
    assert answer.status == 413


def test_everything_around_the_app_is_running(site, visitor):
    code, said = site.check()
    assert code == 0, said
    # An owner must have a second factor here, and every part says so in words.
    page = visitor("platform@demo.test")
    page.goto("/platform/settings")
    expect(page.get_by_text("All well")).to_be_visible()


def test_nothing_went_wrong_unnoticed(site):
    """The last look: no part of the site wrote about a crash."""
    for name in ("api", "worker", "scheduler", "migrate"):
        text = site.log(name).read_text("utf-8", errors="replace")
        assert "Traceback" not in text, text[text.index("Traceback") - 500 :][:3000]
