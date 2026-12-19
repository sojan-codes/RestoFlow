#!/usr/bin/env python3
# /// block
# name = "screens"
# summary = "Open pages of the running app in Chrome as a demo person, and report errors and bad layout."
# effects = "exec"
# example = ["--pages", "", "--out", ".local/screens"]
#
# [returns]
# keys = ["ok", "pictures", "problems"]
# doc = "problems lists up to 12 console errors, failed requests, pages wider than the screen and breaches of WCAG 2.2 AA that axe-core finds; pictures is the number taken; sheets has one overview image per width"
#
# [params]
# pages = { type = "str", required = true, help = "Comma-separated paths; a dot is the start page, ~/stock is the page of the person's first restaurant" }
# role = { type = "str", default = "", help = "Who signs in, as named in the file of demo sign-ins. Empty for a visitor" }
# widths = { type = "str", default = "1440,390", help = "Comma-separated screen widths in pixels" }
# out = { type = "str", default = ".local/screens", help = "Folder for the pictures" }
# base = { type = "str", default = "http://localhost:5173", help = "Address of the running frontend" }
# logins = { type = "str", default = ".local/demo-logins.txt", help = "File written by manage.py seed_demo" }
#
# [stamp]
# verified = "b2637b59976c"
# ///
"""Take pictures of pages of the running development app, and notice what is wrong with them."""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON = ROOT / "backend" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
AXE = ROOT / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
AXE_RUN = """async () => {
  const tags = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']
  const found = await axe.run(document, { runOnly: tags, resultTypes: ['violations'] })
  return found.violations.map((v) => ({
    id: v.id, count: v.nodes.length, example: v.nodes.at(-1).html.slice(0, 90),
  }))
}"""
HEIGHTS = {True: 844, False: 900}  # A phone, and a computer.
COLUMNS = {True: 5, False: 3}
IGNORED = re.compile(r"React DevTools|\[vite\]|WebSocket connection .* closed before|status of 401")


def sign_in(page, args):
    """Through the API, as the form does, and returns the ID of the person's first restaurant."""
    text = (ROOT / args.logins).read_text(encoding="utf-8")
    password = re.search(r"Password for all: (\S+)", text).group(1)
    found = re.search(rf"^{re.escape(args.role)}\s{{2,}}(\S+@\S+)", text, re.M)
    if not found:
        raise ValueError(f"no sign-in for {args.role}")
    api = f"{args.base}/api/v1"
    token = page.request.get(f"{api}/auth/csrf/").json()["csrf_token"]
    answer = page.request.post(
        f"{api}/auth/login/",
        data={"email": found.group(1), "password": password},
        headers={"X-CSRFToken": token, "Referer": args.base},
    )
    if not answer.ok:
        raise ValueError(f"sign-in failed: {answer.status}")
    restaurants = page.request.get(f"{api}/auth/me/").json().get("restaurants") or [{}]
    return restaurants[0].get("id", "")


def photograph(browser, args, width, folder):
    phone = width < 700
    context = browser.new_context(
        viewport={"width": width, "height": HEIGHTS[phone]}, reduced_motion="reduce"
    )
    page = context.new_page()
    restaurant = sign_in(page, args) if args.role else ""
    problems, pictures, where = [], [], {"path": ""}

    def note(kind, text):
        if not IGNORED.search(text):
            problems.append((f"{width} {where['path']}", f"{kind}: {text[:140]}"))

    page.on("console", lambda m: note("console", m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: note("crash", str(e)))
    page.on(
        "response",
        lambda r: note("request", f"{r.status} {r.url.removeprefix(args.base)}")
        if r.status >= 500
        else None,
    )
    axe = AXE.read_text(encoding="utf-8") if AXE.exists() else ""
    context.add_init_script(axe)
    for path in [p for p in args.pages.split(",") if p]:
        where["path"] = path
        address = f"/manage/{restaurant}{path[1:]}" if path[0] == "~" else f"/{path.lstrip('./')}"
        page.goto(args.base + address, wait_until="networkidle")
        # A page is ready once nothing on it says that it is still loading.
        # Not with wait_for_function, which needs eval and so fails under a strict policy.
        page.locator("[role=status] svg.animate-spin").first.wait_for(state="detached")
        # Pictures further down load only when they come into view.
        page.evaluate(
            "async () => { for (let y = 0; y < document.body.scrollHeight; y += 600) {"
            " scrollTo(0, y); await new Promise((r) => setTimeout(r, 40)) } scrollTo(0, 0) }"
        )
        page.wait_for_load_state("networkidle")
        wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
        if wide > 0:
            note("wide", f"{wide} px wider than the screen")
        for rule in page.evaluate(AXE_RUN) if axe else []:
            note("access", f"{rule['id']} {rule['example']}")
        name = re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-") or "start"
        file = folder / f"{width}-{name}.png"
        page.screenshot(path=str(file), full_page=True)
        pictures.append(file)
    context.close()
    return problems, pictures


def sheet(pictures, folder, width):
    """One image with every page side by side, so that a look is quick."""
    from PIL import Image

    cell = 420 if width < 700 else 760
    tallest, columns, gap = int(cell * 2.4), COLUMNS[width < 700], 12
    small = []
    for file in pictures:
        with Image.open(file) as picture:
            scaled = picture.convert("RGB")
            scaled = scaled.resize((cell, round(scaled.height * cell / scaled.width)))
            small.append(scaled.crop((0, 0, cell, min(scaled.height, tallest))))
    rows = [small[i : i + columns] for i in range(0, len(small), columns)]
    size = (
        (cell + gap) * min(columns, len(small)),
        sum(max(p.height for p in row) + gap for row in rows),
    )
    result, top = Image.new("RGB", size, "#888888"), 0
    for row in rows:
        for column, picture in enumerate(row):
            result.paste(picture, (column * (cell + gap), top))
        top += max(p.height for p in row) + gap
    file = folder / f"sheet-{width}.png"
    result.save(file)
    return file.relative_to(ROOT).as_posix() if file.is_relative_to(ROOT) else str(file)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", required=True, help="Comma-separated paths")
    parser.add_argument("--role", default="", help="Who signs in; empty for a visitor")
    parser.add_argument("--widths", default="1440,390", help="Screen widths in pixels")
    parser.add_argument("--out", default=".local/screens", help="Folder for the pictures")
    parser.add_argument("--base", default="http://localhost:5173", help="Address of the frontend")
    parser.add_argument("--logins", default=".local/demo-logins.txt", help="Demo sign-ins")
    args = parser.parse_args()
    if not args.pages:
        return {"ok": True, "pictures": 0, "problems": [], "sheets": []}
    from playwright.sync_api import Error, sync_playwright

    folder = ROOT / args.out
    folder.mkdir(parents=True, exist_ok=True)
    problems, count, sheets = [], 0, []
    try:
        with sync_playwright() as driver:
            browser = driver.chromium.launch(channel="chrome")
            for width in [int(w) for w in args.widths.split(",")]:
                found, pictures = photograph(browser, args, width, folder)
                problems += found
                count += len(pictures)
                sheets.append(sheet(pictures, folder, width))
            browser.close()
    except Error as exc:
        raise ValueError(str(exc).splitlines()[0]) from None
    places = {}
    for place, problem in problems:
        places.setdefault(problem, []).append(place)
    # The same problem on many pages is one line, so that it does not hide the others.
    told = [
        f"{problem} (at {found[0]}{f' and {len(found) - 1} more' if found[1:] else ''})"
        for problem, found in places.items()
    ]
    return {"ok": not told, "pictures": count, "problems": told[:12], "sheets": sheets}


if __name__ == "__main__":
    # Playwright and Pillow live in the project's own environment.
    if PYTHON.exists() and Path(sys.prefix).resolve() != PYTHON.parent.parent.resolve():
        command = [str(PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]]
        sys.exit(subprocess.run(command, cwd=ROOT).returncode)  # noqa: S603
    try:
        answer = main()
        code = 0 if answer["ok"] else 1
    except (OSError, ValueError, ImportError) as exc:
        answer, code = {"error": str(exc)}, 1
    print(json.dumps(answer))
    sys.exit(code)
