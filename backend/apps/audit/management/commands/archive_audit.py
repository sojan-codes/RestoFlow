from django.core.management.base import BaseCommand, CommandError

from apps.audit.archive import ArchiveError, archive_month, load_public_key, next_month


class Command(BaseCommand):
    help = (
        "Move audit records that are past the retention period into encrypted files, month by "
        "month. Run it monthly, with the database role rms_archiver. Then copy the folder to "
        "another place. See docs/AUDIT_RETENTION.md."
    )

    def add_arguments(self, parser):
        parser.add_argument("--folder", required=True, help="Always the same one")
        parser.add_argument("--public-key", required=True, help="From make_archive_key")

    def handle(self, **options):
        try:
            public_key = load_public_key(options["public_key"])
            total = 0
            while period := next_month():
                month, count = archive_month(*period, options["folder"], public_key)
                total += count
                self.stdout.write(f"{month}: {count} records")
        except (ArchiveError, OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f"Done. {total} records moved."))
