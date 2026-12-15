"""Cart service layer: the only code that changes cart reservations.

Every function here runs inside one transaction.atomic() block and changes
stock only through apps.catalog.stock. Any write here counts as cart
activity, so it also refreshes the expiry of every other unexpired HELD
item in the same cart (see docs/ARCHITECTURE.md).

Lock order inside one transaction, matching docs/ARCHITECTURE.md: the cart
row, then every cart item row touched (locked together, ascending by id,
before any product is locked), then the product row.
"""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.cart.models import Cart, CartItem
from apps.catalog import stock
from apps.catalog.models import Product


class OutOfStock(Exception):
    """Not enough stock to satisfy the requested quantity."""

    def __init__(self, available):
        self.available = available
        super().__init__(f"Only {available} unit(s) available.")


class ReservationExpired(Exception):
    """This hold has expired and cannot be refreshed; remove it and add it again."""


def _reservation_minutes():
    return settings.CART_RESERVATION_MINUTES


def _new_expiry(now):
    return now + timedelta(minutes=_reservation_minutes())


def get_cart(request):
    """The caller's existing cart, or None. Read-only: never creates a cart,
    a session, or any other row. Use get_or_create_cart where a write (an
    add) is about to happen instead."""
    if request.user.is_authenticated:
        return Cart.objects.filter(user=request.user).first()

    if not request.session.session_key:
        return None
    cart_id = request.session.get("cart_id")
    if not cart_id:
        return None
    return Cart.objects.filter(pk=cart_id, user__isnull=True).first()


def get_or_create_cart(request):
    """Find the caller's cart, or start one.

    A signed-in user has exactly one cart. A guest cart's id is kept in the
    session data, not found by the current session key, because Django
    rotates the session key at login while keeping the data (see
    docs/ARCHITECTURE.md, "Guest cart merge"). Only call this where a cart is
    actually about to be written to; a page or GET request that finds
    nothing must use get_cart instead, so that merely looking never creates a
    cart or a session.
    """
    if request.user.is_authenticated:
        cart, _ = Cart.objects.get_or_create(user=request.user)
        return cart

    if not request.session.session_key:
        request.session.create()

    cart_id = request.session.get("cart_id")
    if cart_id:
        cart = Cart.objects.filter(pk=cart_id, user__isnull=True).first()
        if cart is not None:
            return cart

    cart = Cart.objects.create(session_key=request.session.session_key)
    request.session["cart_id"] = cart.id
    return cart


def lock_cart_and_items(cart):
    """Lock the cart row, then every one of its item rows, ascending by id.

    Returns (cart, {product_id: item}) so callers never query CartItem again
    and so a product is only ever locked after every item row is locked.
    Public because apps.orders.services (checkout) follows the same lock
    order on the same cart; see docs/ARCHITECTURE.md, "Lock order".
    """
    locked_cart = Cart.objects.select_for_update().get(pk=cart.pk)
    items_by_product = {
        item.product_id: item
        for item in CartItem.objects.select_for_update().filter(cart=locked_cart).order_by("id")
    }
    return locked_cart, items_by_product


def _refresh_other_held_items(items_by_product, now, *, exclude_product_id=None):
    """Cart activity refreshes expiry for every other item still validly held.

    The items are already locked by lock_cart_and_items, so this only saves
    the ones that need a new expires_at.
    """
    expiry = _new_expiry(now)
    for product_id, item in items_by_product.items():
        if product_id == exclude_product_id:
            continue
        if item.hold_status == CartItem.HoldStatus.HELD and item.expires_at and item.expires_at > now:
            item.expires_at = expiry
            item.save(update_fields=["expires_at"])


def add_item(cart, product_id, quantity, *, user=None):
    """Add a product to the cart, reserving stock. Adding again after a hold
    has expired releases the stale hold first and reserves fresh stock."""
    now = timezone.now()
    with transaction.atomic():
        cart, items_by_product = lock_cart_and_items(cart)
        existing = items_by_product.get(product_id)
        product = get_object_or_404(Product.objects.select_for_update(), pk=product_id, is_active=True)

        if existing is not None and existing.hold_status == CartItem.HoldStatus.HELD:
            if existing.expires_at and existing.expires_at > now:
                new_quantity = existing.quantity + quantity
            else:
                # Expired hold: it has not been released yet, so release it
                # ourselves before reserving fresh stock for this add.
                stock.release(product, existing.quantity, user=user, note="cart_expired_on_add")
                new_quantity = quantity
        else:
            new_quantity = quantity

        try:
            stock.reserve(product, quantity, user=user, note="cart_add")
        except stock.InsufficientStock:
            raise OutOfStock(product.stock)

        if existing is not None:
            existing.quantity = new_quantity
            existing.hold_status = CartItem.HoldStatus.HELD
            existing.expires_at = _new_expiry(now)
            existing.save(update_fields=["quantity", "hold_status", "expires_at"])
            item = existing
        else:
            item = CartItem.objects.create(
                cart=cart,
                product=product,
                quantity=new_quantity,
                hold_status=CartItem.HoldStatus.HELD,
                expires_at=_new_expiry(now),
            )

        _refresh_other_held_items(items_by_product, now, exclude_product_id=product_id)
    return item


def update_item(cart, item_id, quantity, *, user=None):
    """Change the quantity of an existing, still-valid hold."""
    now = timezone.now()
    with transaction.atomic():
        cart, items_by_product = lock_cart_and_items(cart)
        item = next((i for i in items_by_product.values() if i.pk == item_id), None)
        if item is None:
            raise Http404("No CartItem matches the given query.")
        product = Product.objects.select_for_update().get(pk=item.product_id)

        if item.hold_status != CartItem.HoldStatus.HELD or not item.expires_at or item.expires_at <= now:
            raise ReservationExpired()

        difference = quantity - item.quantity
        if difference > 0:
            try:
                stock.reserve(product, difference, user=user, note="cart_update")
            except stock.InsufficientStock:
                raise OutOfStock(product.stock)
        elif difference < 0:
            stock.release(product, -difference, user=user, note="cart_update")

        item.quantity = quantity
        item.expires_at = _new_expiry(now)
        item.save(update_fields=["quantity", "expires_at"])

        _refresh_other_held_items(items_by_product, now, exclude_product_id=item.product_id)
    return item


def remove_item(cart, item_id, *, user=None):
    """Remove an item, returning any stock it still holds."""
    now = timezone.now()
    with transaction.atomic():
        cart, items_by_product = lock_cart_and_items(cart)
        item = next((i for i in items_by_product.values() if i.pk == item_id), None)
        if item is None:
            raise Http404("No CartItem matches the given query.")
        product = Product.objects.select_for_update().get(pk=item.product_id)

        if item.hold_status == CartItem.HoldStatus.HELD:
            stock.release(product, item.quantity, user=user, note="cart_remove")

        item.delete()
        _refresh_other_held_items(items_by_product, now, exclude_product_id=item.product_id)
