from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from apps.accounts.models import User
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product


@pytest.fixture
def product(db):
    category = Category.objects.create(name="Tea", slug="tea")
    return Product.objects.create(category=category, name="Tea", slug="tea-1", price=Decimal("10.00"))


@pytest.mark.django_db
def test_a_signed_in_user_has_only_one_cart():
    user = User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")
    Cart.objects.create(user=user)
    with pytest.raises(IntegrityError), transaction.atomic():
        Cart.objects.create(user=user)


@pytest.mark.django_db
def test_guest_carts_have_no_user():
    Cart.objects.create()
    Cart.objects.create()
    assert Cart.objects.filter(user__isnull=True).count() == 2


@pytest.mark.django_db
def test_a_product_appears_once_per_cart(product):
    cart = Cart.objects.create()
    CartItem.objects.create(cart=cart, product=product, quantity=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        CartItem.objects.create(cart=cart, product=product, quantity=2)


@pytest.mark.django_db
def test_cart_item_quantity_must_be_positive(product):
    cart = Cart.objects.create()
    with pytest.raises(IntegrityError), transaction.atomic():
        CartItem.objects.create(cart=cart, product=product, quantity=0)
