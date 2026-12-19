"""A complete site of its own, for the time of a test run.

It has its own database next to the one for development, its own files and free ports, and shows
the built frontend under the real Content Security Policy. So the demo data is never touched, and
nothing has to be started first except the database server.
"""

import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import environ
import psycopg
from psycopg import sql

BACKEND = Path(__file__).resolve().parent.parent
FRONTEND = BACKEND.parent / "frontend"
DATABASE = "rms_browser_tests"


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Site:
    def __init__(self, folder):
        self.folder = folder
        self.programs = []
        web, api = free_port(), free_port()
        self.address, self.api = f"http://localhost:{web}", f"http://127.0.0.1:{api}"
        self.ports = {"web": web, "api": api}
        settings = environ.Env()
        settings.read_env(BACKEND / ".env")
        self.server = settings("DATABASE_URL")
        self.environment = {
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "config.settings.dev",
            "DATABASE_URL": urlunsplit(urlsplit(self.server)._replace(path=f"/{DATABASE}")),
            "REDIS_URL": "",
            "FRONTEND_URL": self.address,
            "PUBLIC_FILES_ROOT": str(folder / "public"),
            "PRIVATE_FILES_ROOT": str(folder / "private"),
            "RMS_BACKEND_URL": self.api,
            "PYTHONUNBUFFERED": "1",
            "PYTHONUTF8": "1",
        }

    # --- starting and stopping ---

    def start(self):
        self.drop_database()
        self.on_server("CREATE DATABASE {}")
        manage = [sys.executable, "manage.py"]
        logins = self.folder / "logins.txt"
        vite = ["node", "node_modules/vite/bin/vite.js"]
        dist = ["--outDir", str(self.folder / "dist")]
        # The two long preparations do not need each other.
        build = self.launch("build", [*vite, "build", "--emptyOutDir", *dist], FRONTEND)
        self.run("migrate", [*manage, "migrate", "--noinput"])
        # Three, so that the owner of the others has more than one.
        self.run("seed", [*manage, "seed_demo", "--logins", str(logins), "--restaurants", "3"])
        self.finish("build", build)
        self.password = re.search(r"Password for all: (\S+)", logins.read_text("utf-8")).group(1)
        address = ["--bind", "127.0.0.1", "--port", str(self.ports["api"])]
        daphne = [sys.executable, "-m", "daphne", *address, "config.asgi:application"]
        preview = ["preview", "--host", "localhost", "--port", str(self.ports["web"])]
        self.programs = [
            self.launch("api", daphne, BACKEND),
            self.launch("worker", [*manage, "db_worker"], BACKEND),
            self.launch("web", [*vite, *preview, *dist], FRONTEND),
        ]
        self.wait_until_ready()

    def stop(self):
        for program in self.programs:
            program.terminate()
        for program in self.programs:
            try:
                program.wait(timeout=10)
            except subprocess.TimeoutExpired:
                program.kill()
                program.wait()
        self.drop_database()

    def launch(self, name, command, folder):
        with self.log(name).open("w", encoding="utf-8") as out:
            return subprocess.Popen(
                command,
                cwd=folder,
                env=self.environment,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
            )

    def run(self, name, command):
        self.finish(name, self.launch(name, command, BACKEND))

    def finish(self, name, program):
        if program.wait(timeout=300):
            raise RuntimeError(f"{name} failed:\n{self.tail(name)}")

    def wait_until_ready(self):
        until = time.monotonic() + 60
        while True:
            for name, program in zip(("api", "worker", "web"), self.programs, strict=True):
                if program.poll() is not None:
                    raise RuntimeError(f"{name} stopped:\n{self.tail(name)}")
            try:
                # Through the frontend, so this proves that all of them answer.
                with urllib.request.urlopen(f"{self.address}/api/v1/health/", timeout=5):  # noqa: S310
                    return
            except urllib.error.URLError, OSError:
                if time.monotonic() > until:
                    raise
                time.sleep(0.2)

    def log(self, name):
        return self.folder / f"{name}.log"

    def tail(self, name):
        return self.log(name).read_text("utf-8", errors="replace")[-3000:]

    def on_server(self, command):
        with psycopg.connect(self.server, autocommit=True) as connection:
            connection.execute(sql.SQL(command).format(sql.Identifier(DATABASE)))

    def drop_database(self):
        self.on_server("DROP DATABASE IF EXISTS {} WITH (FORCE)")

    # --- what tests ask for ---

    def mailed_link(self, recipient, path, *, timeout=30):
        """The address in the latest email to someone. Development prints emails in the worker."""
        wanted = re.compile(rf"^{re.escape(self.address)}{re.escape(path)}\S*", re.M)
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            text = self.log("worker").read_text("utf-8", errors="replace")
            for mail in reversed(text.split("Content-Type: text/plain")):
                if f"To: {recipient}" in mail and (found := wanted.search(mail)):
                    return found.group(0)
            time.sleep(0.2)
        raise AssertionError(f"No email to {recipient} with {path}:\n{self.tail('worker')}")
