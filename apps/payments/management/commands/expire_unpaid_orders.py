"""Cancel unpaid PayHere orders 60 seconds after their 30-minute deadline and
release their stock exactly once. Safe to run as often as you like (every
minute in production); nothing schedules it before Phase 7."""

from django.core.management.base import BaseCommand

from apps.payments.services import expire_unpaid_orders


class Command(BaseCommand):
    help = "Expire unpaid PayHere orders past their deadline and release their stock."

    def add_arguments(self, parser):
        parser.add_argument(
            "--no-lookup", action="store_true", help="Skip the Retrieval API lookup of newly expired orders."
        )

    def handle(self, *args, **options):
        summary = expire_unpaid_orders(lookup=not options["no_lookup"])
        self.stdout.write(
            f"Expired {summary['expired']} order(s); {summary['errors']} error(s); "
            f"{summary['notification_failures']} notification(s) could not be processed."
        )
        lookups = summary.get("lookups")
        if lookups:
            self.stdout.write(
                f"Lookups: {lookups['looked_up']} done, {lookups['found']} with a payment found, "
                f"{lookups['failed']} failed, {lookups['skipped']} skipped (Retrieval API not configured)."
            )
