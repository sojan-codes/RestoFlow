"""The same site, put together as on a server, but without containers.

A PostgreSQL cluster of its own with the roles from deploy/roles.sql, the production settings,
Redis, the scheduler, and Caddy with deploy/Caddyfile in front, over HTTPS. Emails go by SMTP to
a small server in here. Only the addresses inside the Caddyfile are changed.

Needs Caddy (RMS_CADDY, the PATH, or .local/tools/caddy) and Redis (the PATH, or WSL).
"""

import importlib.util
import json
import os
import re
import secrets
import shutil
import socket
import socketserver
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
from email import message_from_bytes, policy

from .site import BACKEND, FRONTEND, Site, free_port

ROOT = BACKEND.parent


def find_caddy():
    local = ROOT / ".local" / "tools" / "caddy" / ("caddy.exe" if os.name == "nt" else "caddy")
    found = os.environ.get("RMS_CADDY") or shutil.which("caddy") or (local.exists() and str(local))
    return found or None


def find_redis():
    if found := shutil.which("redis-server"):
        return [found]
    return ["wsl.exe", "--", "redis-server"] if shutil.which("wsl.exe") else None


def rehearsal(folder):
    """The cluster with the real roles comes from the script that rehearses the rest."""
    spec = importlib.util.spec_from_file_location("rehearse", ROOT / "scripts" / "rehearse.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Rehearsal(folder)


class Mailbox(socketserver.ThreadingTCPServer):
    """Just enough SMTP to take an email and keep it."""

    allow_reuse_address = daemon_threads = True

    class Handler(socketserver.StreamRequestHandler):
        def say(self, text):
            self.wfile.write(f"{text}\r\n".encode())

        def handle(self):
            self.say("220 test")
            while line := self.rfile.readline():
                word = line.split()[0].upper() if line.split() else b""
                if word == b"DATA":
                    self.say("354 go on")
                    text = b""
                    while (line := self.rfile.readline()) not in (b".\r\n", b""):
                        text += line.removeprefix(b".")
                    self.server.mails.append(message_from_bytes(text, policy=policy.default))
                self.say("221 bye" if word == b"QUIT" else "250 ok")
                if word == b"QUIT":
                    return

    def __init__(self):
        super().__init__(("127.0.0.1", 0), self.Handler)
        self.mails = []
        threading.Thread(target=self.serve_forever, daemon=True).start()


class ProductionSite(Site):
    production = True

    def __init__(self, folder):
        super().__init__(folder)
        self.address = f"https://localhost:{self.ports['web']}"
        self.mailbox, self.redis_port = Mailbox(), free_port()
        (folder / "cluster").mkdir()
        self.cluster = rehearsal(folder / "cluster")
        self.development = {**self.environment, "FRONTEND_URL": self.address}
        self.environment |= {
            "DJANGO_SETTINGS_MODULE": "config.settings.prod",
            "DJANGO_SECRET_KEY": secrets.token_hex(32),
            "DJANGO_ALLOWED_HOSTS": "localhost",
            "DJANGO_TRUSTED_PROXY_COUNT": "1",
            "REDIS_URL": f"redis://127.0.0.1:{self.redis_port}/0",
            "FRONTEND_URL": self.address,
            "DEFAULT_FROM_EMAIL": "noreply@site.test",
            "EMAIL_URL": f"smtp://127.0.0.1:{self.mailbox.server_address[1]}",
            "ALERT_EMAIL": "alerts@site.test",
            "ALLOW_SIMULATED_PAYMENTS": "true",  # As on an installation for demonstrations.
            "DATABASE_URL": self.cluster.url("rms_app"),
        }

    def make_database(self):
        self.cluster.start()
        self.cluster.make_database()

    def drop_database(self):
        if (self.folder / "cluster" / "data").exists():
            self.cluster.stop()
            shutil.rmtree(self.folder / "cluster", ignore_errors=True)

    def fill_database(self, manage, logins):
        owner = {**self.environment, "DATABASE_URL": self.cluster.url("rms_owner")}
        self.run("migrate", [*manage, "migrate", "--noinput"], owner)
        # The demo data refuses production settings, but it is written with the app's own role.
        # The key must be the same, because it signs and encrypts.
        names = ("DATABASE_URL", "DJANGO_SECRET_KEY")
        demo = self.development | {name: self.environment[name] for name in names}
        self.seed(manage, logins, demo)

    def serve(self, manage, dist):
        # A local port inside WSL can be reached from Windows as well.
        options = ["--port", str(self.redis_port), "--appendonly", "no", "--dir", "/tmp"]  # noqa: S108
        yield self.launch("redis", [*find_redis(), *options], BACKEND)
        self.wait_for_redis()
        self.redis_says(b'CONFIG SET save ""')  # An empty argument would not survive wsl.exe.
        yield self.launch("api", self.web_command(), BACKEND)
        yield self.launch("worker", [*manage, "db_worker"], BACKEND)
        yield self.launch("scheduler", [*manage, "run_schedule"], BACKEND)
        file = self.folder / "Caddyfile"
        file.write_text(self.caddyfile(dist), encoding="utf-8")
        self.environment["SITE_ADDRESS"] = self.address
        run = [find_caddy(), "run", "--config", str(file), "--adapter", "caddyfile"]
        yield self.launch("web", run, FRONTEND)

    def web_command(self):
        """The one from the Dockerfile, on another port."""
        text = (ROOT / "deploy" / "Dockerfile").read_text("utf-8")
        program, *words = json.loads(re.search(r"^CMD (\[.+\])$", text, re.M).group(1))
        assert program == "daphne"
        words[words.index("--bind") + 1] = "127.0.0.1"
        words[words.index("--port") + 1] = str(self.ports["api"])
        return [sys.executable, "-m", "daphne", *words]

    def caddyfile(self, dist):
        text = (ROOT / "deploy" / "Caddyfile").read_text("utf-8")
        for old, new in {
            "web:8000": f"127.0.0.1:{self.ports['api']}",
            "/srv/media": f'"{(self.folder / "public").as_posix()}"',
            "/srv/frontend": f'"{dist.as_posix()}"',
        }.items():
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        # Its certificate comes from an authority of its own, which must not be installed here.
        self.ports["plain"] = free_port()
        storage = (self.folder / "caddy").as_posix()
        options = f"admin off\nskip_install_trust\nhttp_port {self.ports['plain']}\n"
        return f'{{\n{options}storage file_system "{storage}"\n}}\n{text}'

    def redis_says(self, command):
        with socket.create_connection(("127.0.0.1", self.redis_port), 2) as connection:
            connection.sendall(command + b"\r\n")
            return connection.recv(100)

    def wait_for_redis(self):
        until = time.monotonic() + 60
        while True:
            try:
                if self.redis_says(b"PING").startswith(b"+PONG"):
                    return
            except OSError:
                pass
            if time.monotonic() > until:
                raise RuntimeError(f"Redis does not answer:\n{self.tail('redis')}")
            time.sleep(0.2)

    def stop(self):
        try:
            self.redis_says(b"SHUTDOWN NOSAVE")  # Ending wsl.exe would not end it.
        except OSError:
            pass
        super().stop()
        self.mailbox.shutdown()
        self.mailbox.server_close()

    def open(self, address, **headers):
        """A request without a browser. The certificate is not from a known authority."""
        trusting = ssl._create_unverified_context()  # noqa: S323
        return urllib.request.urlopen(  # noqa: S310
            urllib.request.Request(address, headers=headers),  # noqa: S310
            context=trusting,
            timeout=10,
        )

    def check(self):
        """What "manage.py check_system" says."""
        command = [sys.executable, "manage.py", "check_system"]
        done = subprocess.run(  # noqa: S603
            command, cwd=BACKEND, env=self.environment, capture_output=True, text=True
        )
        return done.returncode, done.stdout + done.stderr

    def mail_texts(self, recipient):
        for mail in reversed(self.mailbox.mails):
            if mail["To"] == recipient:
                yield re.sub(r"\r\n", "\n", mail.get_content())
