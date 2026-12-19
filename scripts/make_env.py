#!/usr/bin/env python3
"""Write deploy/.env with new random passwords. Never overwrites an existing one.

Example: python scripts/make_env.py restaurants.example.com
"""

import argparse
import re
import secrets
import sys
from pathlib import Path

DEPLOY = Path(__file__).resolve().parent.parent / "deploy"
SECRETS = (
    "DJANGO_SECRET_KEY",
    "POSTGRES_PASSWORD",
    "OWNER_DB_PASSWORD",
    "APP_DB_PASSWORD",
    "ARCHIVER_DB_PASSWORD",
    "BACKUP_DB_PASSWORD",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("address", help="The site's address, without https://")
    parser.add_argument("--single", action="store_true", help="For one restaurant only")
    parser.add_argument("--out", type=Path, default=DEPLOY / ".env")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", args.address):
        sys.exit("Give the address like restaurants.example.com, in small letters.")
    if args.out.exists():
        sys.exit(f"{args.out} exists already. Move it away first if you really want a new one.")
    text = (DEPLOY / ".env.example").read_text(encoding="utf-8")
    text = text.replace("restaurants.example.com", args.address)
    for name in SECRETS:
        text = re.sub(rf"^{name}=$", f"{name}={secrets.token_hex(32)}", text, flags=re.M)
    if args.single:
        text = text.replace("SINGLE_RESTAURANT=false", "SINGLE_RESTAURANT=true")
    args.out.touch(mode=0o600)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {args.out}. Now fill in EMAIL_URL, DEFAULT_FROM_EMAIL and ALERT_EMAIL.")


if __name__ == "__main__":
    main()
