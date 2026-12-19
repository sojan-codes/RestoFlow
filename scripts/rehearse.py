#!/usr/bin/env python3
"""Try out what only happens in production, in a PostgreSQL cluster made just for this.

Makes the real roles with deploy/roles.sql, migrates as the owner, works as the app, tries to
break the audit log, archives old records, makes a backup, and restores it into an empty
database. Then everything is deleted again. Touches no existing cluster, database or file.

  backend/.venv/Scripts/python scripts/rehearse.py

Needs the PostgreSQL programs, found on the PATH or in RMS_PG_BIN.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
PASSWORD = "rehearsal"  # noqa: S105 - of a cluster that lives for a minute, on this machine only.
MONTH = "2023-03"


def find_programs():
    folder = os.environ.get("RMS_PG_BIN") or (shutil.which("initdb") or "")
    if folder and Path(folder).is_file():
        folder = str(Path(folder).parent)
    if not folder and os.name == "nt":
        installed = Path("C:/Program Files/PostgreSQL").glob("*/bin/initdb.exe")
        newest = max(installed, key=lambda p: int(p.parts[-3]), default=None)
        folder = str(newest.parent) if newest else ""
    if not folder:
        sys.exit("PostgreSQL programs not found. Set RMS_PG_BIN.")
    return Path(folder)


class Rehearsal:
    def __init__(self, folder):
        self.folder, self.bin = folder, find_programs()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.done = []

    # --- tools ---

    def program(self, name, *arguments, fails=False, **options):
        environment = {**os.environ, "PGPASSWORD": PASSWORD, "RMS_PG_BIN": str(self.bin)}
        result = subprocess.run(
            [str(self.bin / name), *map(str, arguments)],
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            **options,
        )
        return self.outcome(name, result, fails)

    def outcome(self, name, result, fails):
        if bool(result.returncode) != fails:
            expected = "should have been refused" if fails else "failed"
            raise SystemExit(f"{name} {expected}:\n{(result.stdout + result.stderr)[-3000:]}")
        return (result.stdout + result.stderr) if fails else result.stdout

    def url(self, role, database="rms"):
        return f"postgres://{role}:{PASSWORD}@127.0.0.1:{self.port}/{database}"

    def sql(self, role, statement, database="rms", fails=False):
        return self.program(
            "psql",
            *("--host", "127.0.0.1", "--port", self.port, "--username", role),
            *("--dbname", database, "--no-password", "-At", "-v", "ON_ERROR_STOP=1"),
            *("--command", statement),
            fails=fails,
        ).strip()

    def python(self, *arguments, role="rms_app", database="rms", fails=False, cwd=BACKEND):
        environment = {
            **os.environ,
            "DATABASE_URL": self.url(role, database),
            "DJANGO_SETTINGS_MODULE": "config.settings.prod",
            "DJANGO_SECRET_KEY": "rehearsal-" * 6,
            "REDIS_URL": "redis://127.0.0.1:1/0",  # Nothing here sends live events.
            "DJANGO_ALLOWED_HOSTS": "rehearsal.test",
            "FRONTEND_URL": "https://rehearsal.test",
            "DEFAULT_FROM_EMAIL": "noreply@rehearsal.test",
            "EMAIL_URL": "smtp://127.0.0.1:1",
            "PUBLIC_FILES_ROOT": str(self.folder / "public"),
            "PRIVATE_FILES_ROOT": str(self.folder / "private"),
            "DJANGO_TRUSTED_PROXY_COUNT": "1",
            "SINGLE_RESTAURANT": "true",
            "RMS_PG_BIN": str(self.bin),
            "PYTHONIOENCODING": "utf-8",
        }
        result = subprocess.run(
            [sys.executable, *map(str, arguments)],
            cwd=cwd,
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return self.outcome(" ".join(map(str, arguments))[:80], result, fails)

    def manage(self, *arguments, **options):
        return self.python("manage.py", *arguments, **options)

    def ok(self, what):
        self.done.append(what)
        print(f"ok  {what}", file=sys.stderr, flush=True)

    def expect(self, what, found, wanted):
        if found != wanted:
            raise SystemExit(f"{what}: found {found!r}, wanted {wanted!r}")
        self.ok(what)

    # --- the cluster ---

    def start(self):
        data, secret = self.folder / "data", self.folder / "password"
        secret.write_text(PASSWORD)
        self.program(
            "initdb",
            *("--pgdata", data, "--username", "postgres", "--pwfile", secret),
            *("--auth", "scram-sha-256", "--encoding", "UTF8", "--no-locale"),
        )
        options = f"-p {self.port} -c listen_addresses=127.0.0.1 -c fsync=off"
        if os.name != "nt":
            options += f" -k {self.folder}"
        # Without pipes, because the server would keep them open and this would never end.
        subprocess.run(
            [self.bin / "pg_ctl", "start", "-w", "-D", data, "-l", self.folder / "log"]
            + ["-o", options],
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def stop(self):
        subprocess.run(
            [self.bin / "pg_ctl", "stop", "-m", "immediate", "-D", self.folder / "data"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def make_database(self):
        names = ("owner_password", "app_password", "archiver_password", "backup_password")
        passwords = [part for name in names for part in ("-v", f"{name}={PASSWORD}")]
        self.program(
            "psql",
            *("--host", "127.0.0.1", "--port", self.port, "--username", "postgres"),
            *("--dbname", "postgres", "--no-password", *passwords, "-v", "database=rms"),
            *("--file", ROOT / "deploy" / "roles.sql"),
        )
        self.ok("deploy/roles.sql makes the roles and the database")

    # --- the acts ---

    def migrate_and_fill(self):
        self.manage("migrate", "--noinput", role="rms_owner")
        self.ok("the owner migrates an empty database")
        self.manage("check", "--deploy", "--fail-level", "ERROR")
        self.manage("migrate", "--check")
        self.manage(
            "shell",
            "-c",
            "from apps.accounts.models import User;"
            "User.objects.create_user('owner@rehearsal.test', 'x' * 12, full_name='Owner')",
        )
        self.manage("setup_restaurant", "--name", "Rehearsal", "--owner", "owner@rehearsal.test")
        self.ok("the app's role works, and setup_restaurant makes a restaurant")
        self.manage("migrate", "accounts", "zero", fails=True)
        self.sql("rms_app", "ALTER TABLE tenancy_branch DISABLE ROW LEVEL SECURITY", fails=True)
        self.sql("rms_app", "CREATE TABLE mine (id int)", fails=True)
        self.expect("without a restaurant the app sees no branch",
                    self.sql("rms_app", "SELECT count(*) FROM tenancy_branch"), "0")
        for role in ("postgres", "rms_backup"):
            answer = self.manage("check", "--database", "default", role=role, fails=True)
            if "row-level security" not in answer.lower() and "bypass" not in answer.lower():
                raise SystemExit(f"Refused {role} for another reason:\n{answer[-800:]}")
        self.ok("the app refuses to run with a role that sees past row-level security")

    def attack_and_archive(self):
        # Records from long ago, which only an administrator can make up.
        old = (
            "ALTER TABLE audit_auditlog NO FORCE ROW LEVEL SECURITY;"
            "INSERT INTO audit_auditlog (id, created_at, action, source, target_type, details,"
            " restaurant_id, ip) SELECT gen_random_uuid(), '2023-03-01 00:00+00'::timestamptz +"
            " n * interval '1 hour', 'auth.login', 'api', '', '{{}}',"
            " CASE WHEN n % 2 = 0 THEN (SELECT id FROM tenancy_restaurant LIMIT 1) END,"
            " '192.0.2.1' FROM generate_series(1, 100) n;"
            "ALTER TABLE audit_auditlog FORCE ROW LEVEL SECURITY"
        ).replace("{{}}", "{}")
        self.sql("postgres", old)
        fresh = int(self.sql("postgres", "SELECT count(*) FROM audit_auditlog")) - 100
        for statement in (
            "DELETE FROM audit_auditlog",
            "UPDATE audit_auditlog SET action = 'x'",
            "TRUNCATE audit_auditlog",
            "SET ROLE rms_archiver",
        ):
            self.sql("rms_app", statement, fails=True)
        self.sql("rms_owner", "DELETE FROM audit_auditlog", fails=True)
        self.ok("neither the app nor the owner of the tables can change the audit log")
        self.sql("rms_archiver", "UPDATE audit_auditlog SET action = 'x'", fails=True)
        self.sql("rms_archiver", "SELECT * FROM accounts_user", fails=True)
        self.sql("rms_archiver", "SELECT * FROM orders_order", fails=True)
        visible = self.sql("rms_archiver", "SELECT count(*) FROM audit_auditlog"
                           " WHERE created_at > now() - interval '24 months' AND"
                           " restaurant_id IS NOT NULL")
        self.expect("the archiver sees nothing recent of a restaurant", visible, "0")
        self.sql("rms_archiver", "BEGIN; DELETE FROM audit_auditlog WHERE created_at >"
                 " now() - interval '1 year'; ROLLBACK")

        private, public = self.folder / "private.pem", self.folder / "public.pem"
        self.python("-c", KEYS, private, public)
        archive = self.folder / "archive"
        options = ("--folder", archive, "--public-key", public)
        self.manage("archive_audit", *options, fails=True)
        self.expect("a refused archive leaves every record",
                    self.sql("postgres", "SELECT count(*) FROM audit_auditlog"), str(fresh + 100))
        print_out = self.manage("archive_audit", *options, role="rms_archiver")
        self.expect("the archiver moves one month", f"{MONTH}: 100 records" in print_out, True)
        left = int(self.sql("postgres", "SELECT count(*) FROM audit_auditlog"))
        self.expect("and only that month", left, fresh + 1)  # One more says that it happened.
        self.manage("read_archive", "--folder", archive)
        found = self.python("-c", OPEN, archive, private).split()
        self.expect("the offline key opens it, without addresses", found, ["100", "False"])
        for file in archive.glob("*.audit"):
            data = bytearray(file.read_bytes())
            data[-1] ^= 1
            file.write_bytes(data)
            break
        self.manage("read_archive", "--folder", archive, fails=True)
        self.ok("a changed archive is noticed")

    def back_up_and_restore(self):
        files = self.folder / "public"
        (files / "menu").mkdir(parents=True, exist_ok=True)
        (files / "menu" / "momo.webp").write_bytes(b"picture")
        tool, backups = ROOT / "scripts" / "backup.py", self.folder / "backups"
        common = ("make", "--to", backups, "--files", files, "--database")
        self.python(tool, *common, self.url("rms_app"), fails=True)
        self.ok("a backup with a role that cannot see everything is refused")
        for _ in range(2):
            made = json.loads(self.python(tool, *common, self.url("rms_backup"), "--keep", 1))
        self.expect("only as many backups stay as wanted", len(list(backups.iterdir())), 1)
        self.sql("rms_backup", "DELETE FROM accounts_user", fails=True)

        self.sql("postgres", "CREATE DATABASE restored OWNER rms_owner")
        self.sql("postgres", "GRANT USAGE ON SCHEMA public TO rms_app, rms_archiver, rms_backup;"
                 " GRANT USAGE, CREATE ON SCHEMA public TO rms_owner", "restored")
        target = self.folder / "restored-files"
        options = ("--from", made["backup"], "--files", target)
        options += ("--database", self.url("rms_owner", "restored"))
        self.python(tool, "restore", *options)
        counted = "SELECT count(*) FROM {}"
        for table in ("accounts_user", "tenancy_branch", "audit_auditlog", "django_migrations"):
            pair = [self.sql("postgres", counted.format(table), d) for d in ("rms", "restored")]
            self.expect(f"{table} is complete after restoring", pair[1], pair[0])
        self.expect("pictures are back", (target / "menu" / "momo.webp").read_bytes(), b"picture")
        self.python(tool, "restore", *options, fails=True)
        self.ok("restoring over existing data is refused")
        self.manage("migrate", "--check", database="restored")
        self.sql("rms_app", "DELETE FROM audit_auditlog", "restored", fails=True)
        self.expect("restaurants stay separated after restoring",
                    self.sql("rms_app", "SELECT count(*) FROM tenancy_branch", "restored"), "0")
        dump = Path(made["backup"]) / "database.dump"
        data = bytearray(dump.read_bytes())
        data[len(data) // 2] ^= 1
        dump.write_bytes(data)
        self.python(tool, "check", "--from", made["backup"], fails=True)
        self.ok("a damaged backup is noticed")


KEYS = """
import sys
from cryptography.hazmat.primitives import serialization as s
from cryptography.hazmat.primitives.asymmetric import rsa
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
open(sys.argv[1], "wb").write(key.private_bytes(
    s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()))
open(sys.argv[2], "wb").write(key.public_key().public_bytes(
    s.Encoding.PEM, s.PublicFormat.SubjectPublicKeyInfo))
"""
OPEN = """
import sys, django
from pathlib import Path
django.setup()
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from apps.audit.archive import unpack
key = load_pem_private_key(Path(sys.argv[2]).read_bytes(), None)
rows = [r for f in Path(sys.argv[1]).glob("*.audit") for r in unpack(f.read_bytes(), key)]
print(len(rows), any("ip" in r or "192.0.2.1" in str(r) for r in rows))
"""


def main():
    folder = Path(tempfile.mkdtemp(prefix="rms-rehearsal-"))
    rehearsal = Rehearsal(folder)
    try:
        rehearsal.start()
        rehearsal.make_database()
        rehearsal.migrate_and_fill()
        rehearsal.attack_and_archive()
        rehearsal.back_up_and_restore()
        print(json.dumps({"ok": True, "steps": len(rehearsal.done)}))
    finally:
        rehearsal.stop()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
