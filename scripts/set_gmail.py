#!/usr/bin/env python3
"""Send the emails of the development site through your own Gmail account.

  backend/.venv/Scripts/python scripts/set_gmail.py

Asks for the address and an App Password (https://myaccount.google.com/apppasswords), signs in to
Gmail once to see that they work, and only then writes EMAIL_URL and DEFAULT_FROM_EMAIL to
backend/.env. The password is not shown while you type, and never printed. Sends no email.
Restart the worker afterwards. To print emails again, run it with --off.
"""

import argparse
import getpass
import os
import re
import smtplib
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

FILE = Path(__file__).resolve().parent.parent / "backend" / ".env"
NAMES = ("EMAIL_URL", "DEFAULT_FROM_EMAIL")


def keep_private(file):
    """Only for this person and the system. On Windows a new file can be read by whoever can read
    its folder, which may include the accounts that other programs run under."""
    if os.name != "nt":
        return  # Its mode says so already.

    def icacls(*words):
        command = ["icacls", str(file), *words]  # Part of Windows.
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout  # noqa: S603

    me = f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"
    icacls("/reset")  # Also removes what was not inherited but copied from the folder.
    icacls("/inheritance:r", "/grant:r", f"{me}:F", "*S-1-5-18:F")
    if icacls().count(":(") != 2:
        sys.exit(f"Others could still read {file.name}, so nothing was changed.")


def write(file, values):
    """Replace only these lines. All at once, so that a crash cannot leave half a file."""
    lines = file.read_text(encoding="utf-8").splitlines()
    kept = [line for line in lines if line.split("=", 1)[0].strip() not in NAMES]
    text = "\n".join(kept + [f"{name}={value}" for name, value in values.items()]) + "\n"
    new = file.with_name(".env.new")  # Git ignores it, and it does not live long.
    try:
        new.touch(mode=0o600)
        keep_private(new)
        new.write_text(text, encoding="utf-8", newline="\n")
        os.replace(new, file)
    finally:
        new.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--off", action="store_true", help="Print emails again")
    parser.add_argument("--env", type=Path, default=FILE, help="The file to change")
    parser.add_argument("--host", default="smtp.gmail.com")
    args = parser.parse_args()
    if not args.env.exists():
        sys.exit(f"{args.env} does not exist. Run scripts/dev-db.ps1 init first.")
    if args.off:
        write(args.env, {})
        print("Emails are printed again. Restart the worker.")
        return
    address = input("Gmail address to send from: ").strip()
    if not re.fullmatch(r"[^@\s:/]+@[^@\s:/]+\.[^@\s:/]+", address):
        sys.exit("That is not an email address. Nothing was changed.")
    # Google shows it in four groups, and the spaces do not count.
    password = re.sub(r"\s", "", getpass.getpass("App Password (stays hidden): "))
    if not re.fullmatch(r"[a-zA-Z]{16}", password):
        sys.exit(
            "An App Password has exactly 16 letters. This is not your normal Gmail password."
            " Nothing was changed."
        )
    try:
        with smtplib.SMTP(args.host, 587, timeout=20) as server:
            server.starttls()
            server.login(address, password)
    except smtplib.SMTPAuthenticationError:
        sys.exit("Gmail refused this address with this App Password. Nothing was changed.")
    except (OSError, smtplib.SMTPException) as error:
        sys.exit(f"Could not ask Gmail ({type(error).__name__}). Nothing was changed.")
    url = f"smtp+tls://{quote(address, safe='')}:{password}@{args.host}:587"
    write(args.env, {"EMAIL_URL": url, "DEFAULT_FROM_EMAIL": address})
    print("Gmail accepted it, and backend/.env is ready. Restart the worker.")


if __name__ == "__main__":
    main()
