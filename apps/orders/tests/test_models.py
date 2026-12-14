from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.orders.constants import DISTRICT_CHOICES, PROVINCE_CHOICES
from apps.orders.models import Address, Order, OrderItem, StockMovement


@pytest.fixture
def customer(db):
    return User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")


@pytest.fixture
def product(db):
    category = Category.objects.create(name="Tea", slug="tea")
    return Product.objects.create(category=category, name="Tea", slug="tea-1", sku="TEA-1", price=Decimal("10.00"))


def test_there_are_25_districts_in_9_provinces():
    assert len(DISTRICT_CHOICES) == 25
    assert len(PROVINCE_CHOICES) == 9


@pytest.mark.django_db
def test_address_province_follows_district(customer):
    address = Address.objects.create(
        user=customer,
        full_name="Nimal Perera",
        phone="0771234567",
        line1="12 Main Street",
        city="Kandy",
        district="Kandy",
        province="Wrong province",
    )
    address.refresh_from_db()
    assert address.province == "Central"


@pytest.mark.django_db
def test_address_rejects_unknown_district(customer):
    address = Address(
        user=customer,
        full_name="Nimal Perera",
        phone="0771234567",
        line1="12 Main Street",
        city="Nowhere",
        district="Atlantis",
    )
    with pytest.raises(ValidationError):
        address.full_clean()


@pytest.mark.django_db
def test_order_must_have_a_customer():
    with pytest.raises(IntegrityError), transaction.atomic():
        Order.objects.create(
            order_number="SH-0001",
            payment_method=Order.PaymentMethod.COD,
            currency="LKR",
            subtotal=Decimal("10.00"),
            total=Decimal("10.00"),
            placed_at=timezone.now(),
            shipping_full_name="Nimal",
            shipping_phone="0771234567",
            shipping_line1="1 Road",
            shipping_city="Kandy",
            shipping_district="Kandy",
            shipping_province="Central",
        )


def test_order_statuses_are_exactly_the_confirmed_five():
    assert [choice for choice, _ in Order.Status.choices] == [
        "PENDING",
        "PROCESSING",
        "SHIPPED",
        "DELIVERED",
        "CANCELLED",
    ]


@pytest.mark.django_db
def test_order_item_quantity_must_be_positive(customer, product):
    order = Order.objects.create(
        order_number="SH-0002",
        user=customer,
        payment_method=Order.PaymentMethod.COD,
        currency="LKR",
        subtotal=Decimal("10.00"),
        total=Decimal("10.00"),
        shipping_full_name="Nimal",
        shipping_phone="0771234567",
        shipping_line1="1 Road",
        shipping_city="Kandy",
        shipping_district="Kandy",
        shipping_province="Central",
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        OrderItem.objects.create(
            order=order, product=product, product_name="Tea", unit_price=Decimal("10.00"), quantity=0
        )


@pytest.mark.django_db
def test_stock_movement_is_append_only(product):
    movement = StockMovement.objects.create(
        product=product, change=5, reason=StockMovement.Reason.RELEASE
    )
    movement.change = 99
    with pytest.raises(RuntimeError):
        movement.save()
    with pytest.raises(RuntimeError):
        movement.delete()
