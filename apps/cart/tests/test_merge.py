from datetime import timedelta

import pytest
from django.contrib.auth.signals import user_logged_in
from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.cart.models import Cart, CartItem
from apps.cart.signals import merge_guest_cart_into_user_cart
from apps.catalog.models import Product
from apps.catalog.tests.helpers import make_category, make_product


@pytest.fixture
def tea(db):
    return make_category("Tea", "tea")


@pytest.fixture
def user(db):
    return User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")


@pytest.mark.django_db
def test_merge_moves_guest_items_into_a_fresh_user_cart(tea, user):
    product = make_product(tea, "green", units=10)
    guest_cart = Cart.objects.create(session_key="guest-1")
    CartItem.objects.create(
        cart=guest_cart, product=product, quantity=3,
        hold_status=CartItem.HoldStatus.HELD, expires_at=timezone.now() + timedelta(minutes=10),
    )

    merge_guest_cart_into_user_cart(guest_cart.id, user)

    user_cart = Cart.objects.get(user=user)
    item = CartItem.objects.get(cart=user_cart)
    assert item.product_id == product.id
    assert item.quantity == 3
    assert not Cart.objects.filter(pk=guest_cart.pk).exists()
    assert Product.objects.get(pk=product.pk).stock == 10  # unchanged: not reserved again


@pytest.mark.django_db
def test_merge_adds_quantities_for_a_duplicate_product(tea, user):
    product = make_product(tea, "green", units=10)
    guest_cart = Cart.objects.create(session_key="guest-1")
    CartItem.objects.create(
        cart=guest_cart, product=product, quantity=2,
        hold_status=CartItem.HoldStatus.HELD, expires_at=timezone.now() + timedelta(minutes=10),
    )
    user_cart = Cart.objects.create(user=user)
    CartItem.objects.create(
        cart=user_cart, product=product, quantity=1,
        hold_status=CartItem.HoldStatus.HELD, expires_at=timezone.now() + timedelta(minutes=10),
    )
    # The items were created directly here, not through the add-to-cart
    # service, so stock was never actually deducted for them.
    assert Product.objects.get(pk=product.pk).stock == 10

    merge_guest_cart_into_user_cart(guest_cart.id, user)

    item = CartItem.objects.get(cart__user=user)
    assert item.quantity == 3


@pytest.mark.django_db
def test_merge_reserves_again_for_an_expired_guest_hold(tea, user):
    from apps.catalog import stock

    product = make_product(tea, "green", units=10)
    stock.reserve(product, 4)  # pretend this quantity is still held, pending cleanup
    guest_cart = Cart.objects.create(session_key="guest-1")
    CartItem.objects.create(
        cart=guest_cart, product=product, quantity=4,
        hold_status=CartItem.HoldStatus.HELD, expires_at=timezone.now() - timedelta(minutes=1),
    )
    assert Product.objects.get(pk=product.pk).stock == 6

    merge_guest_cart_into_user_cart(guest_cart.id, user)

    item = CartItem.objects.get(cart__user=user)
    assert item.quantity == 4
    assert item.expires_at > timezone.now()
    # Released then reserved again: stock ends up the same as before the merge.
    assert Product.objects.get(pk=product.pk).stock == 6


@pytest.mark.django_db
def test_merge_reduces_quantity_when_the_released_stock_is_no_longer_available(tea, user, monkeypatch):
    from apps.catalog import stock

    product = make_product(tea, "green", units=5)
    stock.reserve(product, 5)  # all 5 are "held" by the expired guest item below
    guest_cart = Cart.objects.create(session_key="guest-1")
    CartItem.objects.create(
        cart=guest_cart, product=product, quantity=5,
        hold_status=CartItem.HoldStatus.HELD, expires_at=timezone.now() - timedelta(minutes=1),
    )

    # Simulate the release not actually freeing anything back (as if another
    # process had already claimed it), so nothing is left to re-reserve.
    import apps.cart.signals as signals_module

    monkeypatch.setattr(signals_module.stock, "release", lambda *args, **kwargs: None)

    shortfalls = merge_guest_cart_into_user_cart(guest_cart.id, user)

    assert not CartItem.objects.filter(cart__user=user).exists()
    assert shortfalls == [{"product": product, "requested": 5, "available": 0}]


@pytest.mark.django_db
def test_merge_runs_twice_changes_nothing_the_second_time(tea, user):
    product = make_product(tea, "green", units=10)
    guest_cart = Cart.objects.create(session_key="guest-1")
    CartItem.objects.create(
        cart=guest_cart, product=product, quantity=2,
        hold_status=CartItem.HoldStatus.HELD, expires_at=timezone.now() + timedelta(minutes=10),
    )
    merge_guest_cart_into_user_cart(guest_cart.id, user)
    before = CartItem.objects.get(cart__user=user).quantity
    # The guest cart id no longer exists; a second merge call is a no-op.
    result = merge_guest_cart_into_user_cart(guest_cart.id, user)
    assert result == []
    assert CartItem.objects.get(cart__user=user).quantity == before


@pytest.mark.django_db
def test_login_view_merges_the_session_cart(tea, user):
    product = make_product(tea, "green", units=10)
    client = Client()
    client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": 2}, content_type="application/json"
    )
    assert client.session.get("cart_id") is not None

    # Phase 4 adds the login view itself; here we fire the same signal
    # Django's login() sends, with the session it would have kept.
    session = client.session
    guest_cart_id = session["cart_id"]
    factory = RequestFactory()
    request = factory.post("/")
    request.session = session
    user_logged_in.send(sender=user.__class__, request=request, user=user)

    assert not Cart.objects.filter(pk=guest_cart_id).exists()
    assert CartItem.objects.filter(cart__user=user, product=product, quantity=2).exists()
