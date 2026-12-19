import getpass
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = (
        "Make the pair of keys for audit archives. Run it on the Platform Owner's own computer, "
        "not on the server. The private key stays offline. Without it no archive can be read."
    )

    def add_arguments(self, parser):
        parser.add_argument("--folder", required=True)

    def handle(self, **options):
        folder = Path(options["folder"])
        private, public = folder / "archive-private.pem", folder / "archive-public.pem"
        if private.exists() or public.exists():
            raise CommandError("There are keys in this folder already.")
        try:
            password = getpass.getpass("Password for the private key: ")
            again = getpass.getpass("Password again: ")
        except EOFError as error:
            raise CommandError("Run this command in a terminal.") from error
        if len(password) < 12 or password != again:
            raise CommandError("Use at least 12 characters, the same twice.")
        key = rsa.generate_private_key(public_exponent=65537, key_size=4096)
        folder.mkdir(parents=True, exist_ok=True)
        private.touch(mode=0o600)
        private.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.BestAvailableEncryption(password.encode()),
            )
        )
        public.write_bytes(
            key.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
        )
        self.stdout.write(
            self.style.SUCCESS(f"Put {public.name} on the server, and keep {private.name} offline.")
        )
