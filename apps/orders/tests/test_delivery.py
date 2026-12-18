"""Delivery fee by district and the free-delivery threshold."""

from decimal import Decimal

import pytest
from django.core import mail

from apps.cart import services as cart_services
from apps.cart.models import Cart
from apps.catalog.tests.helpers import make_category, make_product
from apps.core.models import SiteSettings
from apps.orders import delivery, services
from apps.orders.constants import DISTRICT_CHOICES
from apps.orders.models import DeliveryZone, Order

ADDRESS = {"full_name": "A B", "phone": "0771234567", "line1": "1 Road", "line2": "", "city": "Colombo",
           "district": "Colombo"}


def set_threshold(value):
    site = SiteSettings.load()
    site.free_delivery_threshold = Decimal(value) if value is not None else None
    site.save()


@pytest.mark.django_db
def test_all_25_districts_have_a_zone():
    assert DeliveryZone.objects.count() == 25
    assert set(DeliveryZone.objects.values_list("district", flat=True)) == {d for d, _ in DISTRICT_CHOICES}


@pytest.mark.django_db
def test_fee_depends_on_the_district():
    assert delivery.delivery_fee("Colombo", Decimal("100")) == Decimal("300.00")
    assert delivery.delivery_fee("Jaffna", Decimal("100")) == Decimal("450.00")
    DeliveryZone.objects.filter(district="Jaffna").update(fee=Decimal("725.50"))
    assert delivery.delivery_fee("Jaffna", Decimal("100")) == Decimal("725.50")


@pytest.mark.django_db
@pytest.mark.parametrize("subtotal, expected", [("4999.99", "300.00"), ("5000.00", "0.00"), ("8000.00", "0.00")])
def test_free_delivery_from_the_threshold_inclusive(subtotal, expected):
    set_threshold("5000.00")
    assert delivery.delivery_fee("Colombo", Decimal(subtotal)) == Decimal(expected)


@pytest.mark.django_db
def test_no_threshold_means_never_free():
    set_threshold(None)
    assert delivery.delivery_fee("Colombo", Decimal("1000000")) == Decimal("300.00")


@pytest.mark.django_db
def test_an_inactive_zone_means_no_delivery():
    DeliveryZone.objects.filter(district="Colombo").update(is_active=False)
    with pytest.raises(delivery.DeliveryUnavailable):
        delivery.delivery_fee("Colombo", Decimal("100"))
    assert "Colombo" not in delivery.fee_table()


@pytest.fixture
def cart_with_item(db):
    product = make_product(make_category(), "tea", price="2500.00", units=5)
    cart = Cart.objects.create(session_key="s")
    cart_services.add_item(cart, product.id, 2)
    return cart, product


@pytest.mark.django_db
def test_the_order_copies_the_fee_and_a_later_fee_change_does_not_alter_it(
    cart_with_item, django_capture_on_commit_callbacks
):
    cart, _ = cart_with_item
    with django_capture_on_commit_callbacks(execute=True):
        order = services.place_order(cart, address=ADDRESS, guest_email="g@example.com")
    assert order.delivery_fee == Decimal("300.00")
    assert order.total == Decimal("5300.00")
    DeliveryZone.objects.filter(district="Colombo").update(fee=Decimal("999.00"))
    order.refresh_from_db()
    assert order.delivery_fee == Decimal("300.00")
    body = mail.outbox[0].body
    assert "Delivery (Colombo): LKR 300.00" in body and "Total: LKR 5,300.00" in body


@pytest.mark.django_db
def test_order_at_the_threshold_has_free_delivery(cart_with_item):
    set_threshold("5000.00")
    cart, _ = cart_with_item
    order = services.place_order(cart, address=ADDRESS, guest_email="g@example.com")
    assert order.delivery_fee == Decimal("0.00")
    assert order.total == Decimal("5000.00")


@pytest.mark.django_db
def test_checkout_to_an_inactive_district_creates_nothing_and_keeps_the_cart(cart_with_item):
    cart, product = cart_with_item
    DeliveryZone.objects.filter(district="Colombo").update(is_active=False)
    with pytest.raises(delivery.DeliveryUnavailable):
        services.place_order(cart, address=ADDRESS, guest_email="g@example.com")
    assert not Order.objects.exists()
    assert cart.items.count() == 1
    product.refresh_from_db()
    assert product.stock == 3


@pytest.mark.django_db
def test_checkout_page_shows_the_fee_table_and_threshold(client, cart_with_item):
    product = make_product(make_category("Spice", "spice"), "pepper", price="100.00", units=5)
    set_threshold("5000.00")
    client.post("/api/v1/cart/items/", {"product_id": product.id, "quantity": 1}, content_type="application/json")
    content = client.get("/checkout/").content.decode()
    assert '"Colombo": "300.00"' in content
    assert "Free delivery on orders of LKR 5,000.00 or more" in content
    cart_page = client.get("/cart/").content.decode()
    assert "Delivery is charged by district" in cart_page


@pytest.mark.django_db
def test_unpaid_payhere_orders_are_not_counted_as_sales(cart_with_item):
    from apps.orders.selectors import daily_sales_summary

    cart, _ = cart_with_item
    services.place_order(cart, address=ADDRESS, guest_email="g@example.com", payment_method=Order.PaymentMethod.PAYHERE)
    assert daily_sales_summary()["order_count"] == 0
