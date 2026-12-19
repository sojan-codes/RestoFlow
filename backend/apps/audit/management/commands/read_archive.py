import getpass
import json
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from django.core.management.base import BaseCommand, CommandError

from apps.audit.archive import check_chain, unpack


class Command(BaseCommand):
    help = (
        "Check an audit archive for changed or missing files. With --file and --private-key, "
        "also print the records of one file. Do that on the computer that holds the key."
    )

    def add_arguments(self, parser):
        parser.add_argument("--folder", required=True)
        parser.add_argument("--file", help="Name of one .audit file")
        parser.add_argument("--private-key")

    def handle(self, **options):
        folder = Path(options["folder"])
        if problems := check_chain(folder):
            raise CommandError("\n".join(problems))
        if not options["file"]:
            self.stdout.write(self.style.SUCCESS("Every file is there and unchanged."))
            return
        if not options["private_key"]:
            raise CommandError("Reading a file needs --private-key.")
        try:
            key = serialization.load_pem_private_key(
                Path(options["private_key"]).read_bytes(),
                getpass.getpass("Password of the private key: ").encode(),
            )
            rows = unpack((folder / options["file"]).read_bytes(), key)
        except (OSError, ValueError, EOFError) as error:
            raise CommandError("The file cannot be opened with this key and password.") from error
        for row in rows:
            self.stdout.write(json.dumps(row, ensure_ascii=False))
