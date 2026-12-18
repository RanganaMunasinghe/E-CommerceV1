"""Guest-data retention: anonymise guest orders and guest consent records
older than SiteSettings.guest_data_retention_days. Does nothing while that
value is empty. Safe to run repeatedly; nothing schedules it before Phase 7."""

from django.core.management.base import BaseCommand

from apps.core.models import SiteSettings
from apps.privacy.anonymisation import anonymise_old_guest_data


class Command(BaseCommand):
    help = "Anonymise guest data older than the retention period in site settings."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only count what would be anonymised.")

    def handle(self, *args, dry_run=False, **options):
        days = SiteSettings.load().guest_data_retention_days
        if days is None:
            self.stdout.write("Guest-data retention is not set in site settings. Nothing was changed.")
            return
        orders, consents = anonymise_old_guest_data(days, dry_run=dry_run)
        verb = "Would anonymise" if dry_run else "Anonymised"
        self.stdout.write(
            f"{verb} {orders} guest order(s) and {consents} guest consent record(s) older than {days} day(s)."
        )
