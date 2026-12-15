"""Return stock held by expired cart reservations.

A hold expires logically at its expires_at timestamp; this command is what
physically releases the stock. Idempotent and safe to run concurrently: each
item is handled in its own transaction, locked and re-checked before anything
changes, so a second run (or an overlapping one) finds nothing left to do.
One item failing is reported and skipped; it does not stop the rest.

Schedule this every minute, or at the shortest interval your host allows
(see docs/operations.md).
"""

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.cart.models import Cart, CartItem
from apps.catalog import stock
from apps.catalog.models import Product


class Command(BaseCommand):
    help = "Release stock held by cart reservations whose expiry has passed."

    def handle(self, *args, **options):
        now = timezone.now()
        candidate_ids = list(
            CartItem.objects.filter(
                hold_status=CartItem.HoldStatus.HELD, expires_at__lte=now
            ).values_list("id", flat=True)
        )

        released = 0
        for item_id in candidate_ids:
            try:
                if self._release_one(item_id):
                    released += 1
            except Exception as exc:  # one bad item must not stop the rest
                self.stderr.write(f"Could not release cart item {item_id}: {exc}")

        self.stdout.write(f"Released {released} expired reservation(s).")

    def _release_one(self, item_id):
        now = timezone.now()
        with transaction.atomic():
            # Lock order: the cart row, then the item row, then the product
            # row (see docs/ARCHITECTURE.md). The cart id is read unlocked
            # first, only to know which cart row to lock.
            cart_id = CartItem.objects.filter(pk=item_id).values_list("cart_id", flat=True).first()
            if cart_id is None:
                return False
            Cart.objects.select_for_update().get(pk=cart_id)

            item = (
                CartItem.objects.select_for_update()
                .filter(pk=item_id, hold_status=CartItem.HoldStatus.HELD, expires_at__lte=now)
                .first()
            )
            if item is None:
                # Already refreshed, removed, or released by another run.
                return False
            product = Product.objects.select_for_update().get(pk=item.product_id)
            stock.release(product, item.quantity, note="reservation_expired")
            item.delete()
            return True
