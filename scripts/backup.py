#!/usr/bin/env python3
"""Back up the database and the files, check a backup, or restore one.

  python scripts/backup.py make    --to FOLDER --database URL --files FOLDER [--keep 14]
  python scripts/backup.py check   --from BACKUP
  python scripts/backup.py restore --from BACKUP --database URL --files FOLDER

`make` needs the role rms_backup, because only that one sees every restaurant's rows.
`restore` needs the role rms_owner and an empty database, which deploy/roles.sql makes.

A backup is one folder with a dump, the files and a list of checksums. It holds personal data
and is not encrypted: store it on an encrypted disk, or encrypt the copy that leaves the
server. docs/INSTALL.md shows how. Standard library only.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit


def tool(name):
    """A PostgreSQL program, from RMS_PG_BIN if set."""
    folder = os.environ.get("RMS_PG_BIN")
    found = shutil.which(name, path=folder) if folder else shutil.which(name)
    if not found:
        sys.exit(f"{name} was not found. Install the PostgreSQL client, or set RMS_PG_BIN.")
    return found


def connection(url):
    """Arguments and environment. The password stays out of the list of processes."""
    parts = urlsplit(url)
    if not parts.hostname or not parts.username:
        sys.exit("Give the database as postgres://user:password@host:port/name")
    arguments = ["--host", parts.hostname, "--port", str(parts.port or 5432)]
    arguments += ["--username", unquote(parts.username), "--dbname", parts.path.lstrip("/")]
    return arguments, {**os.environ, "PGPASSWORD": unquote(parts.password or "")}


def run(name, url, *arguments):
    base, environment = connection(url)
    command = [tool(name), *base, "--no-password", *arguments]
    result = subprocess.run(command, env=environment, capture_output=True, text=True)
    if result.returncode:
        sys.exit(f"{name} failed:\n{result.stderr.strip()[-2000:]}")
    return result.stdout


def checksum(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def count_rows(url):
    """{table: rows}, counted one by one, for comparing after a restore."""
    sql = (
        "SELECT relname, (xpath('/row/n/text()', query_to_xml(format("
        "'SELECT count(*) AS n FROM public.%I', relname), false, true, '')))[1]::text"
        " FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'"
    )
    lines = run("psql", url, "--tuples-only", "--no-align", "--command", sql).splitlines()
    return {name: int(n) for name, n in (line.split("|") for line in lines if line)}


def make(args):
    started = time.strftime("%Y-%m-%dT%H%M%S")
    final = args.to / f"rms-{started}"
    folder = args.to / f"unfinished-{started}"
    folder.mkdir(parents=True)
    folder.chmod(0o700)
    if run("psql", args.database, "-At", "--command",
           "SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user").strip() != "t":
        folder.rmdir()
        sys.exit("This role cannot see every row, so the backup would be empty. Use rms_backup.")
    rows = count_rows(args.database)
    run("pg_dump", args.database, "--format", "custom", "--file", str(folder / "database.dump"))
    with tarfile.open(folder / "files.tar", "w") as archive:
        archive.add(args.files, arcname=".")
    names = ("database.dump", "files.tar")
    (folder / "backup.json").write_text(
        json.dumps(
            {
                "made": started,
                "sha256": {name: checksum(folder / name) for name in names},
                # Counted just before, so a busy database may hold a few more rows.
                "rows": rows,
            },
            indent=2,
        )
    )
    folder.rename(final)  # Whatever has this name is complete.
    old = sorted(args.to.glob("rms-*"))[: -args.keep]
    for backup in old:
        shutil.rmtree(backup)
    print(json.dumps({"backup": str(final), "tables": len(rows), "deleted_old": len(old)}))


def check(args):
    described = json.loads((args.source / "backup.json").read_text())
    for name, expected in described["sha256"].items():
        if checksum(args.source / name) != expected:
            sys.exit(f"{name} is damaged.")
    subprocess.run(
        [tool("pg_restore"), "--list", str(args.source / "database.dump")],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    return described


def restore(args):
    described = check(args)
    if count_rows(args.database):
        sys.exit("This database is not empty. Restore into a new one.")
    args.files.mkdir(parents=True, exist_ok=True)
    if any(args.files.iterdir()):
        sys.exit(f"{args.files} is not empty.")
    run(
        "pg_restore",
        args.database,
        "--exit-on-error",
        "--single-transaction",
        "--no-owner",
        str(args.source / "database.dump"),
    )
    with tarfile.open(args.source / "files.tar") as archive:
        archive.extractall(args.files, filter="data")
    print(json.dumps({"restored": described["made"], "tables": len(described["rows"])}))


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("make", "check", "restore"):
        command = commands.add_parser(name)
        if name == "make":
            command.add_argument("--to", type=Path, required=True)
            command.add_argument("--keep", type=int, default=14, help="How many backups to keep")
        else:
            command.add_argument("--from", dest="source", type=Path, required=True)
        if name != "check":
            command.add_argument("--database", default=os.environ.get("DATABASE_URL"))
            command.add_argument("--files", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "make":
        if args.keep < 1:
            sys.exit("Keep at least one backup.")
        make(args)
    elif args.command == "check":
        print(json.dumps({"ok": True, "made": check(args)["made"]}))
    else:
        restore(args)


if __name__ == "__main__":
    main()
