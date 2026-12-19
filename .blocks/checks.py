#!/usr/bin/env python3
# /// block
# name = "checks"
# summary = "Run the project's backend and frontend checks at the same time, and say which failed and why."
# effects = "exec"
# example = ["--only", "ruff", "--logs", ".local/checks"]
#
# [returns]
# keys = ["ok", "steps"]
# doc = "steps maps each step to ok, seconds and the last telling line; a failed step also has the path of its log"
#
# [params]
# only = { type = "str", default = "", help = "Comma-separated steps: tests, ruff, format, migrations, schema, types, lint, vitest, build, browser. Empty runs all" }
# logs = { type = "str", default = ".local/checks", help = "Folder for one log per step" }
# workers = { type = "int", default = 6, min = 1, max = 16, help = "Processes for the backend tests" }
# tests = { type = "str", default = "", help = "Extra words for pytest, such as a file or -k name" }
#
# [stamp]
# verified = "01ba1d37a2d8"
# ///
"""Run the checks of backend/ and frontend/ side by side and print one line about each."""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TELLING = re.compile(r"passed|failed|error|no tests ran|changed|formatted|built in|Tests ", re.I)
COLOUR = re.compile(r"\x1b\[[0-9;]*m")
# The block runner keeps the current folder off the import path; the project needs it there.
ENVIRONMENT = {k: v for k, v in os.environ.items() if k not in ("PYTHONSAFEPATH", "PYTHONPATH")}


def plans(args, temporary):
    """{step: (folder, command, (made file, kept file) or None)}"""
    backend, frontend = ROOT / "backend", ROOT / "frontend"
    scripts = backend / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    python, ruff = str(scripts / "python"), str(scripts / "ruff")
    npx, npm = shutil.which("npx") or "npx", shutil.which("npm") or "npm"
    schema, types = str(temporary / "openapi.yaml"), str(temporary / "schema.d.ts")
    pytest = [python, "-m", "pytest", "-q", "-n", str(args.workers), "--dist", "worksteal"]
    spectacular = [python, "manage.py", "spectacular", "--validate", "--fail-on-warn", "--file"]
    generate = [npx, "openapi-typescript", "../backend/openapi.yaml", "-o"]
    return {
        "tests": (backend, [*pytest, *shlex.split(args.tests)], None),
        "ruff": (backend, [ruff, "check", "."], None),
        "format": (backend, [ruff, "format", "--check", "."], None),
        "migrations": (
            backend,
            [python, "manage.py", "makemigrations", "--check", "--dry-run"],
            None,
        ),
        "schema": (backend, [*spectacular, schema], (schema, backend / "openapi.yaml")),
        "types": (frontend, [*generate, types], (types, frontend / "src/api/schema.d.ts")),
        "lint": (frontend, [npm, "run", "lint"], None),
        "vitest": (frontend, [npx, "vitest", "run", "--maxWorkers=3"], None),
        "build": (frontend, [npm, "run", "build"], None),
        "browser": (
            backend,
            [python, "-m", "pytest", "-q", "-c", "browser_tests/pytest.ini", "browser_tests"],
            None,
        ),
    }


def run(name, folder, command, compare, logs):
    started = time.monotonic()
    log = logs / f"{name}.log"
    with log.open("w", encoding="utf-8") as out:
        code = subprocess.run(  # noqa: S603
            command,
            cwd=folder,
            env=ENVIRONMENT,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        ).returncode
    lines = COLOUR.sub("", log.read_text(encoding="utf-8", errors="replace")).splitlines()
    said = [line.strip() for line in lines if TELLING.search(line)]
    result = {
        "ok": code == 0,
        "seconds": round(time.monotonic() - started),
        "said": (said or [line for line in lines if line.strip()] or [""])[-1][:160],
    }
    if compare and code == 0:
        made, kept = (Path(p).read_text(encoding="utf-8").splitlines() for p in compare)
        if made != kept:
            result |= {"ok": False, "said": f"{Path(compare[1]).name} is out of date"}
    if not result["ok"]:
        result["log"] = str(log.relative_to(ROOT)) if log.is_relative_to(ROOT) else str(log)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", default="", help="Comma-separated steps; empty runs all")
    parser.add_argument("--logs", default=".local/checks", help="Folder for one log per step")
    parser.add_argument("--workers", type=int, default=6, help="Processes for the backend tests")
    parser.add_argument("--tests", default="", help="Extra words for pytest")
    args = parser.parse_args()
    logs = ROOT / args.logs
    logs.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        steps = plans(args, Path(temporary))
        wanted = [name for name in args.only.split(",") if name] or list(steps)
        unknown = [name for name in wanted if name not in steps]
        if unknown:
            raise ValueError(f"unknown steps: {', '.join(unknown)}")
        # The browser waits only so long for a page, so it gets the computer to itself.
        together = [name for name in wanted if name != "browser"]
        with ThreadPoolExecutor(len(together) or 1) as pool:
            jobs = {name: pool.submit(run, name, *steps[name], logs) for name in together}
            results = {name: job.result() for name, job in jobs.items()}
        if "browser" in wanted:
            results["browser"] = run("browser", *steps["browser"], logs)
    return {"ok": all(r["ok"] for r in results.values()), "steps": results}


if __name__ == "__main__":
    try:
        answer = main()
        code = 0 if answer["ok"] else 1
    except (OSError, ValueError) as exc:
        answer, code = {"error": str(exc)}, 1
    print(json.dumps(answer))
    sys.exit(code)
