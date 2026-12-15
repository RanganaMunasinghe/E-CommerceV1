from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.cart.models import Cart, CartItem
from apps.catalog.models import Product
from apps.catalog.tests.helpers import make_category, make_product


@pytest.fixture
def tea(db):
    return make_category("Tea", "tea")


@pytest.fixture
def product(tea):
    return make_product(tea, "green-tea", units=10)


def make_held_item(cart, product, quantity, *, expires_in_minutes):
    from apps.catalog import stock

    stock.reserve(product, quantity)
    return CartItem.objects.create(
        cart=cart,
        product=product,
        quantity=quantity,
        hold_status=CartItem.HoldStatus.HELD,
        expires_at=timezone.now() + timedelta(minutes=expires_in_minutes),
    )


def run_command():
    out = StringIO()
    call_command("release_expired_reservations", stdout=out)
    return out.getvalue()


@pytest.mark.django_db
def test_expired_item_releases_its_stock_and_is_removed(product):
    cart = Cart.objects.create(session_key="guest-1")
    item = make_held_item(cart, product, 3, expires_in_minutes=-1)

    run_command()

    assert not CartItem.objects.filter(pk=item.pk).exists()
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_unexpired_item_is_left_alone(product):
    cart = Cart.objects.create(session_key="guest-1")
    item = make_held_item(cart, product, 3, expires_in_minutes=10)

    run_command()

    assert CartItem.objects.filter(pk=item.pk).exists()
    assert Product.objects.get(pk=product.pk).stock == 7


@pytest.mark.django_db
def test_running_twice_releases_stock_only_once(product):
    cart = Cart.objects.create(session_key="guest-1")
    make_held_item(cart, product, 3, expires_in_minutes=-1)

    run_command()
    run_command()

    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_each_item_is_handled_independently_so_one_failure_does_not_stop_the_rest(product, tea, monkeypatch):
    cart = Cart.objects.create(session_key="guest-1")
    bad_item = make_held_item(cart, product, 3, expires_in_minutes=-1)
    other_product = make_product(tea, "black-tea", units=10)
    good_item = make_held_item(cart, other_product, 2, expires_in_minutes=-1)

    from apps.cart.management.commands import release_expired_reservations as command_module

    original_release_one = command_module.Command._release_one

    def flaky_release_one(self, item_id):
        if item_id == bad_item.id:
            raise RuntimeError("boom")
        return original_release_one(self, item_id)

    monkeypatch.setattr(command_module.Command, "_release_one", flaky_release_one)

    err = StringIO()
    call_command("release_expired_reservations", stderr=err)

    assert "boom" in err.getvalue()
    assert CartItem.objects.filter(pk=bad_item.pk).exists()  # left untouched by the failure
    assert not CartItem.objects.filter(pk=good_item.pk).exists()  # processed independently
    assert Product.objects.get(pk=other_product.pk).stock == 10


@pytest.mark.django_db
def test_output_reports_how_many_were_released(product):
    cart = Cart.objects.create(session_key="guest-1")
    make_held_item(cart, product, 3, expires_in_minutes=-1)
    output = run_command()
    assert "Released 1 expired reservation(s)." in output
