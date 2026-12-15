"""Guest cart merge on login (see docs/ARCHITECTURE.md, "Guest cart merge").

Logging in is cart activity: every held item gets a fresh expiry. Units
still held in either cart move across without being reserved again; units
whose hold had already expired are released and reserved again, up to what
is still available. The customer is told about every reduced item.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.signals import user_logged_in
from django.db import transaction
from django.dispatch import receiver
from django.utils import timezone

from apps.cart.models import Cart, CartItem
from apps.catalog import stock
from apps.catalog.models import Product


def merge_guest_cart_into_user_cart(guest_cart_id, user, *, request=None):
    """Move every item from the guest cart into the user's cart, product by product."""
    now = timezone.now()
    expiry = now + timedelta(minutes=settings.CART_RESERVATION_MINUTES)
    shortfalls = []

    with transaction.atomic():
        user_cart, _ = Cart.objects.get_or_create(user=user)
        if guest_cart_id == user_cart.pk:
            return shortfalls

        cart_ids = sorted({guest_cart_id, user_cart.pk})
        carts = {c.pk: c for c in Cart.objects.select_for_update().order_by("id").filter(pk__in=cart_ids)}
        guest_cart = carts.get(guest_cart_id)
        user_cart = carts.get(user_cart.pk)
        if guest_cart is None:
            return shortfalls

        # Lock every item row from both carts together, ascending by id, so no
        # product is ever locked before every cart item row is (see
        # docs/ARCHITECTURE.md, "Lock order").
        all_items = list(
            CartItem.objects.select_for_update().filter(cart_id__in=cart_ids).order_by("id")
        )
        guest_items = {i.product_id: i for i in all_items if i.cart_id == guest_cart.pk}
        user_items = {i.product_id: i for i in all_items if i.cart_id == user_cart.pk}

        for product_id in sorted(set(guest_items) | set(user_items)):
            guest_item = guest_items.get(product_id)
            user_item = user_items.get(product_id)

            # The product is locked once per id, ascending, after every cart
            # item row above is already locked.
            product = Product.objects.select_for_update().get(pk=product_id)

            held_quantity = 0
            wanted_quantity = 0
            for item in filter(None, [guest_item, user_item]):
                if item.hold_status != CartItem.HoldStatus.HELD:
                    continue
                if item.expires_at and item.expires_at > now:
                    held_quantity += item.quantity
                else:
                    # Expired but not yet cleaned up: release it ourselves and
                    # try to reserve the same amount again below.
                    stock.release(product, item.quantity, user=user, note="cart_merge_expired")
                    wanted_quantity += item.quantity

            final_quantity = held_quantity
            if wanted_quantity:
                reservable = min(wanted_quantity, product.stock)
                if reservable > 0:
                    stock.reserve(product, reservable, user=user, note="cart_merge")
                    final_quantity += reservable
                if reservable < wanted_quantity:
                    shortfalls.append({"product": product, "requested": wanted_quantity, "available": reservable})

            if final_quantity > 0:
                CartItem.objects.update_or_create(
                    cart=user_cart,
                    product_id=product_id,
                    defaults={
                        "quantity": final_quantity,
                        "hold_status": CartItem.HoldStatus.HELD,
                        "expires_at": expiry,
                    },
                )
            elif user_item is not None:
                user_item.delete()

        # Deleting the guest cart cascades to any of its items left untouched.
        guest_cart.delete()

    if request is not None:
        for shortfall in shortfalls:
            if shortfall["available"] == 0:
                note = f"{shortfall['product'].name} is no longer available and was removed from your cart."
            else:
                note = (
                    f"Only {shortfall['available']} unit(s) of {shortfall['product'].name} were still "
                    "available, so your cart quantity was reduced."
                )
            messages.warning(request, note)

    return shortfalls


@receiver(user_logged_in)
def merge_cart_on_login(sender, request, user, **kwargs):
    guest_cart_id = request.session.pop("cart_id", None)
    if not guest_cart_id:
        return
    merge_guest_cart_into_user_cart(guest_cart_id, user, request=request)
