#!/usr/bin/env python3
"""How the app behaves on a busy evening. Only for a development or test installation.

Several tables order at once while waiters and the kitchen keep their screens open, and other
people look at menus. Prints how long answers took, and fails if too many were slow or wrong.

  python scripts/load_test.py --base http://127.0.0.1:8010 --logins .local/demo-logins.txt

Every order goes to the demo restaurant, and the visits are closed at the end. Standard library
only. Nothing else should run on the computer meanwhile, or the numbers mean nothing.
"""

import argparse
import http.cookiejar
import json
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter, defaultdict
from pathlib import Path

SLUG = "himal-kitchen"


class Person:
    """A browser with its own cookies."""

    def __init__(self, base, results):
        self.base, self.results = base, results
        jar = urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        self.opener = urllib.request.build_opener(jar)

    def call(self, name, path, data=None, headers=None):
        extra = {"Accept": "application/json", "Referer": self.base, **(headers or {})}
        body = None
        if data is not None:
            token = self.send("csrf", "/auth/csrf/", None, {})["csrf_token"]
            extra |= {"X-CSRFToken": token, "Content-Type": "application/json"}
            body = json.dumps(data).encode()
        return self.send(name, path, body, extra)

    def send(self, name, path, body, headers):
        request = urllib.request.Request(f"{self.base}/api/v1{path}", body, headers)
        started = time.perf_counter()
        status, text = 0, b""
        try:
            with self.opener.open(request, timeout=30) as answer:
                status, text = answer.status, answer.read()
        except urllib.error.HTTPError as error:
            status, text = error.code, error.read()
        except OSError:
            pass
        self.results.add(name, status, time.perf_counter() - started)
        if status >= 400 or not status:
            raise Failed(f"{name}: {status} {text[:200]!r}")
        return json.loads(text) if text else None


class Failed(RuntimeError):
    pass


class Results:
    def __init__(self):
        self.lock = threading.Lock()
        self.times, self.statuses = defaultdict(list), Counter()

    def add(self, name, status, seconds):
        with self.lock:
            self.times[name].append(seconds)
            self.statuses[status] += 1


def sign_in(base, results, logins, role):
    text = Path(logins).read_text(encoding="utf-8")
    password = re.search(r"Password for all: (\S+)", text).group(1)
    email = re.search(rf"^{role}\s{{2,}}(\S+)", text, re.M).group(1)
    person = Person(base, results)
    person.call("sign in", "/auth/login/", {"email": email, "password": password})
    return person


def guest(base, results, token, dishes, stop, problems):
    """Sits down, orders three times, and keeps looking at the order."""
    try:
        me = Person(base, results)
        public = f"/public/{SLUG}"
        me.call("join table", f"{public}/sessions/", {"token": token, "display_name": "Load"})
        for round_ in range(3):
            for dish in dishes[round_ : round_ + 2]:
                me.call("add to cart", f"{public}/cart/", dish)
            key = {"Idempotency-Key": uuid.uuid4().hex}
            me.call("send order", f"{public}/orders/", {}, key)
            for _ in range(4):
                if stop.wait(0.5):
                    return
                me.call("see visit", f"{public}/session/")
    except Failed as error:
        problems.append(str(error))


def repeat(person, name, path, every, stop, problems):
    while not stop.is_set():
        try:
            person.call(name, path)
        except Failed as error:
            problems.append(str(error))
        stop.wait(every)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--base", default="http://127.0.0.1:8010")
    parser.add_argument("--logins", default=".local/demo-logins.txt")
    parser.add_argument("--screens", type=int, default=10, help="Staff screens kept open")
    parser.add_argument("--visitors", type=int, default=10, help="People looking at menus")
    parser.add_argument("--slowest", type=float, default=1.0, help="Seconds that 95 %% must beat")
    args = parser.parse_args()
    if not re.match(r"https?://(localhost|127\.0\.0\.1|\[::1\])(:|/|$)", args.base):
        sys.exit("Only against this computer. It would fill a real restaurant with orders.")

    results, problems, stop = Results(), [], threading.Event()
    setup = Results()
    manager = sign_in(args.base, setup, args.logins, "Manager")
    restaurant = manager.call("me", "/auth/me/")["restaurants"][0]["id"]
    branch = manager.call("access", f"/restaurants/{restaurant}/access/")["branches"][0]["id"]
    api = f"/restaurants/{restaurant}/branches/{branch}"
    free = [
        table
        for table in manager.call("tables", f"{api}/tables/")["results"]
        if not table["is_occupied"]
    ]
    codes = [
        manager.call("code", f"{api}/tables/{table['id']}/qr/")["url"].rsplit("/", 1)[1]
        for table in free
    ]
    menu = manager.call("menu", f"/public/{SLUG}/menu/?branch={branch}")["items"]
    dishes = [
        {"item_id": item["id"], "quantity": 1, "options": []}
        for item in menu
        if item["is_available"] and not any(g["min_choices"] for g in item["option_groups"])
    ]
    if not codes or len(dishes) < 4:
        sys.exit("The demo restaurant has no free table or too few dishes. Run seed_demo.")

    threads = [
        threading.Thread(
            target=guest, args=(args.base, results, code, dishes[n % 3 :], stop, problems)
        )
        for n, code in enumerate(codes)
    ]
    screens = (("kitchen screen", "kitchen"), ("service screen", "sessions"))
    others = []
    for n in range(args.screens):
        # One person at several screens, as a manager has them. Signing in is not measured.
        person = Person(args.base, results)
        person.opener = manager.opener
        name, path = screens[n % 2]
        others.append((person, name, f"{api}/{path}/", 1.0))
    for n in range(args.visitors):
        path = f"/public/{SLUG}/menu/?branch={branch}" if n % 2 else "/discover/home/"
        others.append(
            (Person(args.base, results), "menu" if n % 2 else "start page", path, 1.0)
        )
    threads += [
        threading.Thread(target=repeat, args=(*entry, stop, problems)) for entry in others
    ]
    started = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads[: len(codes)]:
        thread.join()
    stop.set()
    for thread in threads:
        thread.join()
    seconds = time.perf_counter() - started

    for visit in manager.call("visits", f"{api}/sessions/")["results"]:
        if "Load" in visit["guests"]:
            for order in visit["orders"]:
                manager.call("ready", f"{api}/kitchen/orders/{order['id']}/ready/", {})
                manager.call("serve", f"{api}/orders/{order['id']}/serve/", {})
            data = {"reason": "Load test"}
            manager.call("close", f"{api}/sessions/{visit['id']}/close/", data)

    every = sorted(t for times in results.times.values() for t in times)
    rows = {
        name: {
            "count": len(times),
            "half_ms": round(statistics.median(times) * 1000),
            "p95_ms": round(sorted(times)[int(len(times) * 0.95)] * 1000),
        }
        for name, times in sorted(results.times.items())
    }
    p95 = every[int(len(every) * 0.95)]
    good = not problems and p95 <= args.slowest
    print(
        json.dumps(
            {
                "ok": good,
                "tables": len(codes),
                "requests": len(every),
                "per_second": round(len(every) / seconds, 1),
                "p95_ms": round(p95 * 1000),
                "slowest_ms": round(every[-1] * 1000),
                "problems": problems[:5],
                "by_request": rows,
            },
            indent=1,
        )
    )
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
