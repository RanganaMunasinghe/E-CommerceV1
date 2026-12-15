"""Real concurrency tests for checkout.

SQLite ignores select_for_update() and gives no row-locking guarantee (see
docs/ARCHITECTURE.md, "Database limitation"), so these are skipped there and
run for real only on PostgreSQL, which CI uses (.github/workflows/ci.yml).
Each test starts real threads with their own database connections, so the
race is genuine, not simulated. See apps/cart/tests/test_concurrency.py for
the same pattern used for cart operations.
"""

import threading
from datetime import timedelta

import pytest
from django.db import connection, connections
from django.utils import timezone

from apps.cart import services as cart_services
from apps.cart.management.commands.release_expired_reservations import Command as ReleaseExpired
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Product
from apps.catalog.tests.helpers import make_category, make_product
from apps.orders import services
from apps.orders.models import Order

requires_postgres = pytest.mark.skipif(
    connection.vendor != "postgresql",
    reason="SQLite ignores select_for_update() and cannot prove a real race; run on PostgreSQL (see CI).",
)

ADDRESS = {
    "full_name": "Nimal Perera",
    "phone": "0771234567",
    "line1": "12 Main Street",
    "line2": "",
    "city": "Kandy",
    "district": "Kandy",
}


def run_in_threads(targets):
    """Run each callable in its own thread with its own DB connection, and wait for all of them."""
    results = [None] * len(targets)
    errors = [None] * len(targets)

    def wrap(index, target):
        try:
            results[index] = target()
        except Exception as exc:  # captured and re-raised on the main thread
            errors[index] = exc
        finally:
            connections.close_all()

    threads = [threading.Thread(target=wrap, args=(i, target)) for i, target in enumerate(targets)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results, errors


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_checkout_races_cart_expiry_cleanup():
    """Checkout and release_expired_reservations both try to act on the same
    expired hold. Whichever locks the cart row first wins; the other must see
    that outcome, not double-release or create a half-finished order (see
    docs/ARCHITECTURE.md, "Races": "Cleanup and checkout")."""
    category = make_category("Tea", "tea")
    product = make_product(category, "racing-checkout", units=5)
    cart = Cart.objects.create(session_key="guest-checkout-race")
    item = cart_services.add_item(cart, product.id, 3)  # stock now 2
    CartItem.objects.filter(pk=item.pk).update(expires_at=timezone.now() - timedelta(minutes=1))

    barrier = threading.Barrier(2)

    def do_checkout():
        barrier.wait(timeout=5)
        try:
            services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")
            return "order_placed"
        except services.EmptyCart:
            return "empty_cart"

    def do_cleanup():
        barrier.wait(timeout=5)
        return ReleaseExpired()._release_one(item.id)

    results, errors = run_in_threads([do_checkout, do_cleanup])

    assert errors == [None, None]
    checkout_result, cleanup_result = results
    if checkout_result == "order_placed":
        # Checkout won the race: it transferred the hold itself, so cleanup
        # must find nothing left to release.
        assert cleanup_result is False
        order = Order.objects.get()
        assert order.items.get().quantity == 3
        assert Product.objects.get(pk=product.pk).stock == 2
    else:
        # Cleanup won: it released the hold and deleted the item before
        # checkout ever saw it, so checkout finds an empty cart.
        assert checkout_result == "empty_cart"
        assert cleanup_result is True
        assert not Order.objects.exists()
        assert Product.objects.get(pk=product.pk).stock == 5


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_checkout_races_the_customer_removing_the_item_from_their_cart():
    """Checkout and a customer clicking "remove" on the same cart item, in
    another tab, at the same time. Both lock the cart row first (see
    docs/ARCHITECTURE.md, "Lock order"), so exactly one must win: either the
    order is placed with that item, or it is removed and checkout finds the
    cart empty. Neither outcome may leave stock inconsistent."""
    category = make_category("Tea", "tea")
    product = make_product(category, "racing-removal", units=5)
    cart = Cart.objects.create(session_key="guest-removal-race")
    item = cart_services.add_item(cart, product.id, 2)  # stock now 3

    barrier = threading.Barrier(2)

    def do_checkout():
        barrier.wait(timeout=5)
        try:
            services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")
            return "order_placed"
        except services.EmptyCart:
            return "empty_cart"

    def do_remove():
        barrier.wait(timeout=5)
        try:
            cart_services.remove_item(cart, item.id)
            return "removed"
        except Exception:
            return "remove_failed"

    results, errors = run_in_threads([do_checkout, do_remove])

    assert errors == [None, None]
    checkout_result, remove_result = results
    if checkout_result == "order_placed":
        # Checkout won: it transferred and deleted the item itself, so the
        # concurrent remove finds nothing there to remove.
        assert remove_result == "remove_failed"
        assert Order.objects.get().items.get().quantity == 2
        assert Product.objects.get(pk=product.pk).stock == 3
    else:
        # The removal won: stock went back, and checkout then finds the cart
        # empty and creates no order.
        assert checkout_result == "empty_cart"
        assert remove_result == "removed"
        assert not Order.objects.exists()
        assert Product.objects.get(pk=product.pk).stock == 5


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_two_concurrent_checkouts_of_the_same_cart_create_only_one_order():
    """Double submit: the same cart checked out by two concurrent requests
    (see docs/ARCHITECTURE.md, "Races": "Checkout submitted twice")."""
    category = make_category("Tea", "tea")
    product = make_product(category, "double-submit", units=5)
    cart = Cart.objects.create(session_key="guest-double-submit")
    cart_services.add_item(cart, product.id, 2)

    barrier = threading.Barrier(2)

    def do_checkout():
        barrier.wait(timeout=5)
        try:
            services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")
            return "order_placed"
        except services.EmptyCart:
            return "empty_cart"

    results, errors = run_in_threads([do_checkout, do_checkout])

    assert errors == [None, None]
    assert sorted(results) == ["empty_cart", "order_placed"]
    assert Order.objects.count() == 1
    assert Product.objects.get(pk=product.pk).stock == 3


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_two_concurrent_cancellations_of_the_same_order_release_stock_only_once():
    category = make_category("Tea", "tea")
    product = make_product(category, "cancel-race", units=5)
    cart = Cart.objects.create(session_key="guest-cancel-race")
    cart_services.add_item(cart, product.id, 3)
    order = services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")  # stock now 2

    barrier = threading.Barrier(2)

    def do_cancel():
        barrier.wait(timeout=5)
        try:
            services.cancel_order(order)
            return "cancelled"
        except services.CannotCancel:
            return "already_cancelled"

    results, errors = run_in_threads([do_cancel, do_cancel])

    assert errors == [None, None]
    assert sorted(results) == ["already_cancelled", "cancelled"]
    assert Product.objects.get(pk=product.pk).stock == 5
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_staff_cancel_races_customer_cancel_of_the_same_order():
    """A staff cancellation and the customer's own cancellation of the same
    PENDING order at once. Both lock the Order row (see
    docs/ARCHITECTURE.md, "Lock order"); whichever wins releases stock, and
    the other finds it already CANCELLED (see "Races": "Cancellation and
    payment confirmation" follows the same single-winner shape)."""
    category = make_category("Tea", "tea")
    product = make_product(category, "staff-vs-customer-cancel", units=5)
    cart = Cart.objects.create(session_key="guest-staff-vs-customer")
    cart_services.add_item(cart, product.id, 3)  # stock now 2
    order = services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")

    barrier = threading.Barrier(2)

    def do_customer_cancel():
        barrier.wait(timeout=5)
        try:
            services.cancel_order(order, by=Order.CancelReason.CUSTOMER)
            return "cancelled"
        except services.CannotCancel:
            return "already_cancelled"

    def do_staff_cancel():
        barrier.wait(timeout=5)
        try:
            services.cancel_order(order, by=Order.CancelReason.STAFF)
            return "cancelled"
        except services.CannotCancel:
            return "already_cancelled"

    results, errors = run_in_threads([do_customer_cancel, do_staff_cancel])

    assert errors == [None, None]
    assert sorted(results) == ["already_cancelled", "cancelled"]
    # Stock was released by exactly one of the two attempts.
    assert Product.objects.get(pk=product.pk).stock == 5
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_two_staff_changing_the_same_order_at_once():
    """Two staff act on the same PROCESSING order at the same instant: one
    advances it to SHIPPED, the other cancels it. Both lock the Order row
    under update_order_status, so only one of the two can apply; the loser
    must see the order has already moved and be refused, never silently
    overwritten (see docs/ARCHITECTURE.md, "Lock order")."""
    category = make_category("Tea", "tea")
    product = make_product(category, "two-staff-race", units=5)
    cart = Cart.objects.create(session_key="guest-two-staff")
    cart_services.add_item(cart, product.id, 2)  # stock now 3
    order = services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")
    order.status = Order.Status.PROCESSING
    order.save(update_fields=["status"])

    barrier = threading.Barrier(2)

    def do_ship():
        barrier.wait(timeout=5)
        try:
            services.update_order_status(order, Order.Status.SHIPPED, by=Order.CancelReason.STAFF)
            return "shipped"
        except services.InvalidTransition:
            return "rejected"

    def do_cancel():
        barrier.wait(timeout=5)
        try:
            services.update_order_status(order, Order.Status.CANCELLED, by=Order.CancelReason.STAFF)
            return "cancelled"
        except services.InvalidTransition:
            return "rejected"

    results, errors = run_in_threads([do_ship, do_cancel])

    assert errors == [None, None]
    # Exactly one of the two staff actions applied; the other was rejected
    # because the order had already moved under its lock.
    assert sorted(results) == ["rejected", "shipped"] or sorted(results) == ["cancelled", "rejected"]
    order.refresh_from_db()
    assert order.status in (Order.Status.SHIPPED, Order.Status.CANCELLED)
    if order.status == Order.Status.CANCELLED:
        assert Product.objects.get(pk=product.pk).stock == 5
    else:
        assert Product.objects.get(pk=product.pk).stock == 3
