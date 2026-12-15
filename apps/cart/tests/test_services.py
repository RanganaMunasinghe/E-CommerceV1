from datetime import timedelta
from decimal import Decimal

import pytest
from django.test import RequestFactory
from django.utils import timezone

from apps.accounts.models import User
from apps.cart import services
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Product
from apps.catalog.tests.helpers import make_category, make_product
from apps.orders.models import StockMovement


@pytest.fixture
def tea(db):
    return make_category("Tea", "tea")


@pytest.fixture
def product(tea):
    return make_product(tea, "green-tea", name="Green Tea", price="100.00", units=10)


@pytest.fixture
def cart(db):
    return Cart.objects.create(session_key="guest-session")


def total_units(product):
    """Available stock plus everything currently held for it, as an invariant check."""
    available = Product.objects.get(pk=product.pk).stock
    held = sum(
        item.quantity
        for item in CartItem.objects.filter(product=product, hold_status=CartItem.HoldStatus.HELD)
    )
    return available + held


# ---- add ----

@pytest.mark.django_db
def test_add_item_reserves_stock(cart, product):
    item = services.add_item(cart, product.id, 3)
    assert item.quantity == 3
    assert item.hold_status == CartItem.HoldStatus.HELD
    assert Product.objects.get(pk=product.pk).stock == 7
    assert total_units(product) == 10


@pytest.mark.django_db
def test_add_item_twice_accumulates_quantity_on_one_row(cart, product):
    services.add_item(cart, product.id, 2)
    item = services.add_item(cart, product.id, 3)
    assert CartItem.objects.filter(cart=cart, product=product).count() == 1
    assert item.quantity == 5
    assert Product.objects.get(pk=product.pk).stock == 5


@pytest.mark.django_db
def test_add_item_sets_an_expiry_fifteen_minutes_out(cart, product):
    before = timezone.now()
    item = services.add_item(cart, product.id, 1)
    assert item.expires_at > before + timedelta(minutes=14)
    assert item.expires_at <= before + timedelta(minutes=15, seconds=5)


@pytest.mark.django_db
def test_add_item_out_of_stock_raises_and_changes_nothing(cart, product):
    with pytest.raises(services.OutOfStock) as exc_info:
        services.add_item(cart, product.id, 11)
    assert exc_info.value.available == 10
    assert Product.objects.get(pk=product.pk).stock == 10
    assert not CartItem.objects.filter(cart=cart, product=product).exists()


@pytest.mark.django_db
def test_add_item_refreshes_expiry_of_other_held_items(cart, tea):
    first = make_product(tea, "first", units=5)
    second = make_product(tea, "second", units=5)
    item1 = services.add_item(cart, first.id, 1)
    CartItem.objects.filter(pk=item1.pk).update(expires_at=timezone.now() + timedelta(minutes=1))
    before_refresh = CartItem.objects.get(pk=item1.pk).expires_at
    services.add_item(cart, second.id, 1)
    after_refresh = CartItem.objects.get(pk=item1.pk).expires_at
    assert after_refresh > before_refresh + timedelta(minutes=10)


@pytest.mark.django_db
def test_adding_an_expired_item_again_releases_the_old_hold_and_reserves_fresh(cart, product):
    item = services.add_item(cart, product.id, 4)
    CartItem.objects.filter(pk=item.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    # Stock is still deducted (6 left) because cleanup has not run yet.
    assert Product.objects.get(pk=product.pk).stock == 6

    refreshed = services.add_item(cart, product.id, 2)
    assert refreshed.quantity == 2
    assert refreshed.expires_at > timezone.now()
    assert Product.objects.get(pk=product.pk).stock == 8
    assert total_units(product) == 10


# ---- update ----

@pytest.mark.django_db
def test_update_item_increases_reservation(cart, product):
    item = services.add_item(cart, product.id, 2)
    services.update_item(cart, item.id, 5)
    assert CartItem.objects.get(pk=item.pk).quantity == 5
    assert Product.objects.get(pk=product.pk).stock == 5


@pytest.mark.django_db
def test_update_item_decreases_and_releases_the_difference(cart, product):
    item = services.add_item(cart, product.id, 5)
    services.update_item(cart, item.id, 2)
    assert CartItem.objects.get(pk=item.pk).quantity == 2
    assert Product.objects.get(pk=product.pk).stock == 8


@pytest.mark.django_db
def test_update_item_beyond_available_stock_raises_and_changes_nothing(cart, product):
    item = services.add_item(cart, product.id, 2)
    with pytest.raises(services.OutOfStock):
        services.update_item(cart, item.id, 100)
    assert CartItem.objects.get(pk=item.pk).quantity == 2
    assert Product.objects.get(pk=product.pk).stock == 8


@pytest.mark.django_db
def test_update_item_refreshes_its_own_expiry(cart, product):
    item = services.add_item(cart, product.id, 2)
    CartItem.objects.filter(pk=item.pk).update(expires_at=timezone.now() + timedelta(minutes=1))
    services.update_item(cart, item.id, 3)
    assert CartItem.objects.get(pk=item.pk).expires_at > timezone.now() + timedelta(minutes=10)


@pytest.mark.django_db
def test_update_an_expired_but_uncleaned_item_cannot_be_refreshed(cart, product):
    item = services.add_item(cart, product.id, 2)
    CartItem.objects.filter(pk=item.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    with pytest.raises(services.ReservationExpired):
        services.update_item(cart, item.id, 3)
    assert CartItem.objects.get(pk=item.pk).quantity == 2
    assert Product.objects.get(pk=product.pk).stock == 8


# ---- remove ----

@pytest.mark.django_db
def test_remove_item_releases_stock_and_deletes_the_row(cart, product):
    item = services.add_item(cart, product.id, 4)
    services.remove_item(cart, item.id)
    assert not CartItem.objects.filter(pk=item.pk).exists()
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_removing_twice_only_releases_once(cart, product):
    from django.http import Http404

    item = services.add_item(cart, product.id, 4)
    services.remove_item(cart, item.id)
    with pytest.raises(Http404):
        services.remove_item(cart, item.id)
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_removing_an_already_expired_but_uncleaned_item_still_returns_its_stock(cart, product):
    item = services.add_item(cart, product.id, 4)
    CartItem.objects.filter(pk=item.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    services.remove_item(cart, item.id)
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_every_operation_leaves_stock_and_holds_summing_to_the_original_total(cart, product):
    item = services.add_item(cart, product.id, 3)
    assert total_units(product) == 10
    services.update_item(cart, item.id, 7)
    assert total_units(product) == 10
    services.remove_item(cart, item.id)
    assert total_units(product) == 10


# ---- StockMovement bookkeeping ----

@pytest.mark.django_db
def test_add_update_and_remove_each_write_a_stock_movement(cart, product):
    before = StockMovement.objects.count()
    item = services.add_item(cart, product.id, 2)
    services.update_item(cart, item.id, 5)
    services.remove_item(cart, item.id)
    assert StockMovement.objects.count() == before + 3


# ---- get_or_create_cart ----

@pytest.fixture
def rf():
    return RequestFactory()


def _with_session(request):
    from django.contrib.sessions.middleware import SessionMiddleware

    SessionMiddleware(lambda r: None).process_request(request)
    request.session.save()
    return request


@pytest.mark.django_db
def test_get_or_create_cart_returns_one_cart_for_a_signed_in_user(rf):
    user = User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")
    request = _with_session(rf.get("/"))
    request.user = user
    first = services.get_or_create_cart(request)
    second = services.get_or_create_cart(request)
    assert first.pk == second.pk
    assert first.user_id == user.id


@pytest.mark.django_db
def test_get_or_create_cart_reuses_the_same_guest_cart_across_requests(rf):
    from django.contrib.auth.models import AnonymousUser

    request = _with_session(rf.get("/"))
    request.user = AnonymousUser()
    first = services.get_or_create_cart(request)

    # A later request in the same session (same session data) finds the same cart.
    later = _with_session(rf.get("/"))
    later.session = request.session
    later.user = AnonymousUser()
    second = services.get_or_create_cart(later)
    assert first.pk == second.pk
