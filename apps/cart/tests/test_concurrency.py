"""Real concurrency tests.

SQLite ignores select_for_update() and gives no row-locking guarantee (see
docs/ARCHITECTURE.md, "Database limitation"), so these tests are skipped
there and run for real only on PostgreSQL, which CI uses
(.github/workflows/ci.yml). Each test starts real threads with their own
database connections, so the race is genuine, not simulated.
"""

import threading
from datetime import timedelta

import pytest
from django.db import connection, connections, models
from django.utils import timezone

from apps.cart import services
from apps.cart.models import Cart, CartItem
from apps.catalog import stock
from apps.catalog.models import Product
from apps.catalog.tests.helpers import make_category, make_product

requires_postgres = pytest.mark.skipif(
    connection.vendor != "postgresql",
    reason="SQLite ignores select_for_update() and cannot prove a real race; run on PostgreSQL (see CI).",
)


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
def test_simultaneous_adds_for_the_last_unit_oversell_exactly_one_winner():
    category = make_category("Tea", "tea")
    product = make_product(category, "last-unit", units=1)
    cart_a = Cart.objects.create(session_key="guest-a")
    cart_b = Cart.objects.create(session_key="guest-b")

    barrier = threading.Barrier(2)

    def attempt(cart, quantity):
        barrier.wait(timeout=5)
        try:
            services.add_item(cart, product.id, quantity)
            return "won"
        except services.OutOfStock:
            return "lost"

    results, errors = run_in_threads([lambda: attempt(cart_a, 1), lambda: attempt(cart_b, 1)])

    assert errors == [None, None]
    assert sorted(results) == ["lost", "won"]
    assert Product.objects.get(pk=product.pk).stock == 0


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_many_simultaneous_adds_never_take_stock_below_zero():
    category = make_category("Tea", "tea")
    product = make_product(category, "five-units", units=5)
    carts = [Cart.objects.create(session_key=f"guest-{i}") for i in range(10)]

    barrier = threading.Barrier(10)

    def attempt(cart):
        barrier.wait(timeout=5)
        try:
            services.add_item(cart, product.id, 1)
            return "won"
        except services.OutOfStock:
            return "lost"

    results, errors = run_in_threads([lambda c=cart: attempt(c) for cart in carts])

    assert errors == [None] * 10
    assert results.count("won") == 5
    assert results.count("lost") == 5
    assert Product.objects.get(pk=product.pk).stock == 0
    assert CartItem.objects.filter(product=product).count() == 5


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_two_concurrent_releases_of_one_expired_item_release_stock_only_once():
    category = make_category("Tea", "tea")
    product = make_product(category, "expiring", units=10)
    cart = Cart.objects.create(session_key="guest-x")
    stock.reserve(product, 4)
    item = CartItem.objects.create(
        cart=cart,
        product=product,
        quantity=4,
        hold_status=CartItem.HoldStatus.HELD,
        expires_at=timezone.now() - timedelta(minutes=1),
    )

    from apps.cart.management.commands.release_expired_reservations import Command

    barrier = threading.Barrier(2)

    def release_via_command():
        barrier.wait(timeout=5)
        return Command()._release_one(item.id)

    def release_via_remove():
        barrier.wait(timeout=5)
        try:
            services.remove_item(cart, item.id)
            return True
        except Exception:
            return False

    results, errors = run_in_threads([release_via_command, release_via_remove])

    assert errors == [None, None]
    # Exactly one of the two actually found the item still there to release.
    assert sum(1 for r in results if r) == 1
    assert Product.objects.get(pk=product.pk).stock == 10
    assert not CartItem.objects.filter(pk=item.pk).exists()


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_add_and_update_on_the_same_item_do_not_deadlock_and_stay_consistent():
    """add_item and update_item must lock in the same order (cart, then cart
    items, then product); before the fix, add_item locked product before the
    cart item while update_item did the opposite, which can deadlock two
    concurrent transactions that each hold what the other wants next."""
    category = make_category("Tea", "tea")
    product = make_product(category, "contended", units=10)
    cart = Cart.objects.create(session_key="guest-z")
    item = services.add_item(cart, product.id, 3)  # stock now 7

    barrier = threading.Barrier(2)

    def add_more():
        barrier.wait(timeout=5)
        services.add_item(cart, product.id, 2)
        return "added"

    def update_to_five():
        barrier.wait(timeout=5)
        services.update_item(cart, item.id, 5)
        return "updated"

    results, errors = run_in_threads([add_more, update_to_five])

    assert errors == [None, None]
    assert sorted(results) == ["added", "updated"]
    held = CartItem.objects.filter(product=product).aggregate(total=models.Sum("quantity"))["total"] or 0
    assert held + Product.objects.get(pk=product.pk).stock == 10


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_add_and_remove_on_the_same_item_do_not_deadlock_and_stay_consistent():
    """Same lock-order concern as above, this time against remove_item, which
    also used to lock in the opposite order from add_item."""
    category = make_category("Tea", "tea")
    product = make_product(category, "contended-2", units=10)
    cart = Cart.objects.create(session_key="guest-w")
    item = services.add_item(cart, product.id, 3)  # stock now 7

    barrier = threading.Barrier(2)

    def add_more():
        barrier.wait(timeout=5)
        services.add_item(cart, product.id, 2)
        return "added"

    def remove_it():
        barrier.wait(timeout=5)
        try:
            services.remove_item(cart, item.id)
            return "removed"
        except Exception:
            return "remove_failed"

    results, errors = run_in_threads([add_more, remove_it])

    assert errors == [None, None]
    assert sorted(results) == ["added", "removed"]
    held = CartItem.objects.filter(product=product).aggregate(total=models.Sum("quantity"))["total"] or 0
    assert held + Product.objects.get(pk=product.pk).stock == 10


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_refresh_racing_expiry_only_succeeds_while_the_hold_is_still_valid():
    category = make_category("Tea", "tea")
    product = make_product(category, "racing", units=10)
    cart = Cart.objects.create(session_key="guest-y")
    item = services.add_item(cart, product.id, 2)
    # Put it right on the edge: already due for release.
    CartItem.objects.filter(pk=item.pk).update(expires_at=timezone.now() - timedelta(seconds=1))

    from apps.cart.management.commands.release_expired_reservations import Command

    barrier = threading.Barrier(2)

    def refresh():
        barrier.wait(timeout=5)
        try:
            services.update_item(cart, item.id, 3)
            return "refreshed"
        except services.ReservationExpired:
            return "expired"

    def cleanup():
        barrier.wait(timeout=5)
        return Command()._release_one(item.id)

    results, errors = run_in_threads([refresh, cleanup])

    assert errors == [None, None]
    refresh_result, cleanup_result = results
    if refresh_result == "refreshed":
        # The refresh won the race: cleanup must then find nothing to do.
        assert cleanup_result is False
        assert Product.objects.get(pk=product.pk).stock == 7
    else:
        # Cleanup won: the refresh must see it as expired, not silently succeed.
        assert refresh_result == "expired"
        assert cleanup_result is True
        assert Product.objects.get(pk=product.pk).stock == 10
