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
VITE = "node_modules/vite/bin/vite.js"


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Site:
    production = False

    def __init__(self, folder):
        self.folder = folder
        self.programs = {}
        self.recovery_codes = {}  # Of people who signed in with a second factor.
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
            "EMAIL_URL": "",  # Never real emails, whatever backend/.env says.
            "FRONTEND_URL": self.address,
            "PUBLIC_FILES_ROOT": str(folder / "public"),
            "PRIVATE_FILES_ROOT": str(folder / "private"),
            "RMS_BACKEND_URL": self.api,
            "PYTHONUNBUFFERED": "1",
            "PYTHONUTF8": "1",
        }

    # --- starting and stopping ---

    def start(self):
        self.make_database()
        manage = [sys.executable, "manage.py"]
        logins = self.folder / "logins.txt"
        dist = self.folder / "dist"
        # The two long preparations do not need each other.
        command = ["node", VITE, "build", "--emptyOutDir", "--outDir", str(dist)]
        build = self.launch("build", command, FRONTEND)
        self.fill_database(manage, logins)
        self.finish("build", build)
        self.password = re.search(r"Password for all: (\S+)", logins.read_text("utf-8")).group(1)
        for program in self.serve(manage, dist):
            self.programs[program.name] = program
        self.wait_until_ready()

    def make_database(self):
        self.drop_database()
        self.on_server("CREATE DATABASE {}")

    def fill_database(self, manage, logins):
        self.run("migrate", [*manage, "migrate", "--noinput"])
        self.seed(manage, logins)

    def seed(self, manage, logins, environment=None):
        # Three restaurants, so that the owner of the others has more than one.
        options = ["--logins", str(logins), "--restaurants", "3"]
        self.run("seed", [*manage, "seed_demo", *options], environment)

    def serve(self, manage, dist):
        address = ["--bind", "127.0.0.1", "--port", str(self.ports["api"])]
        daphne = [sys.executable, "-m", "daphne", *address, "config.asgi:application"]
        yield self.launch("api", daphne, BACKEND)
        # Its reloader starts a second process, which would go on after this one was stopped.
        yield self.launch("worker", [*manage, "db_worker", "--no-reload"], BACKEND)
        preview = ["--host", "localhost", "--port", str(self.ports["web"]), "--outDir", str(dist)]
        yield self.launch("web", ["node", VITE, "preview", *preview], FRONTEND)

    def stop(self):
        for program in self.programs.values():
            program.terminate()
        for program in self.programs.values():
            try:
                program.wait(timeout=10)
            except subprocess.TimeoutExpired:
                program.kill()
                program.wait()
        self.drop_database()

    def launch(self, name, command, folder, environment=None):
        with self.log(name).open("w", encoding="utf-8") as out:
            program = subprocess.Popen(
                command,
                cwd=folder,
                env=environment or self.environment,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
            )
        program.name = name
        return program

    def run(self, name, command, environment=None):
        self.finish(name, self.launch(name, command, BACKEND, environment))

    def finish(self, name, program):
        if program.wait(timeout=300):
            raise RuntimeError(f"{name} failed:\n{self.tail(name)}")

    def wait_until_ready(self):
        until = time.monotonic() + 60
        while True:
            for name, program in self.programs.items():
                if program.poll() is not None:
                    raise RuntimeError(f"{name} stopped:\n{self.tail(name)}")
            try:
                # Through the frontend, so this proves that all of them answer.
                with self.open(f"{self.address}/api/v1/health/"):
                    return
            except urllib.error.URLError, OSError:
                if time.monotonic() > until:
                    raise
                time.sleep(0.2)

    def open(self, address):
        return urllib.request.urlopen(address, timeout=10)  # noqa: S310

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
        """The address in the latest email to someone."""
        wanted = re.compile(rf"^{re.escape(self.address)}{re.escape(path)}\S*", re.M)
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            for text in self.mail_texts(recipient):
                if found := wanted.search(text):
                    return found.group(0)
            time.sleep(0.2)
        raise AssertionError(f"No email to {recipient} with {path}:\n{self.tail('worker')}")

    def wait_for_mail(self, recipient, words, *, timeout=30):
        """Until an email with these words has come. Others to the same person do not count."""
        until = time.monotonic() + timeout
        while not any(words in text for text in self.mail_texts(recipient)):
            assert time.monotonic() < until, f"No email to {recipient} says {words!r}"
            time.sleep(0.2)

    def mail_texts(self, recipient):
        """What was sent to someone, the latest first. Development prints it in the worker."""
        printed = self.log("worker").read_text("utf-8", errors="replace")
        for mail in reversed(printed.split("Content-Type: text/plain")):
            if f"To: {recipient}" in mail:
                yield mail
