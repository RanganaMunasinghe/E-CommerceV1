"""Checkout with PayHere through the web pages: pay, return and cancel.
The return page is not proof of payment."""

from datetime import timedelta

import pytest
from django.test import Client
from django.urls import reverse

from apps.cart.models import CartItem
from apps.catalog.tests.helpers import make_category, make_product
from apps.orders.models import Order
from apps.payments import payhere
from conftest import FAKE_MERCHANT_SECRET

CHECKOUT = {
    "email": "guest@example.com",
    "full_name": "Nimal Perera",
    "phone": "0771234567",
    "line1": "12 Main Street",
    "city": "Galle",
    "district": "Galle",
    "payment_method": "PAYHERE",
    "accept_privacy": "on",
}


@pytest.fixture
def product(db):
    return make_product(make_category(), "green-tea", price="100.00", units=10)


def guest_checkout(product, **changes):
    client = Client()
    client.post(reverse("api-cart-items"), {"product_id": product.id, "quantity": 2}, content_type="application/json")
    response = client.post(reverse("checkout"), dict(CHECKOUT, **changes))
    return client, response


@pytest.mark.django_db
def test_checkout_offers_payhere_only_when_configured(product, settings):
    client = Client()
    client.post(reverse("api-cart-items"), {"product_id": product.id, "quantity": 1}, content_type="application/json")
    assert "PayHere" in client.get(reverse("checkout")).content.decode()
    settings.PAYHERE_MERCHANT_ID = ""
    assert "Pay online with PayHere" not in client.get(reverse("checkout")).content.decode()


@pytest.mark.django_db
def test_payhere_checkout_redirects_to_a_pay_page_with_a_server_built_form(product):
    client, response = guest_checkout(product)
    order = Order.objects.get()
    assert response.status_code == 302
    assert response["Location"] == reverse("payhere_pay", args=[order.order_number])
    assert order.payment_method == Order.PaymentMethod.PAYHERE
    assert order.stock_status == Order.StockStatus.HELD
    assert not CartItem.objects.exists()

    page = client.get(response["Location"]).content.decode()
    assert 'action="https://sandbox.payhere.lk/pay/checkout"' in page
    assert payhere.checkout_hash(order.order_number, order.total, order.currency) in page
    assert 'name="amount" value="650.00"' in page  # 200.00 + Galle 450.00
    assert 'name="notify_url" value="https://shop.example.test/payments/payhere/notify/"' in page
    assert FAKE_MERCHANT_SECRET not in page


@pytest.mark.django_db
def test_another_session_cannot_open_the_pay_return_or_cancel_page(product):
    guest_checkout(product)
    number = Order.objects.get().order_number
    stranger = Client()
    for name in ("payhere_pay", "payhere_return", "payhere_cancel"):
        assert stranger.get(reverse(name, args=[number])).status_code == 404


@pytest.mark.django_db
def test_the_return_page_is_not_proof_of_payment(product):
    client, _ = guest_checkout(product)
    order = Order.objects.get()
    response = client.get(reverse("payhere_return", args=[order.order_number]), follow=True)
    assert "waiting for PayHere to confirm" in response.content.decode()
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.UNPAID


@pytest.mark.django_db
def test_the_cancel_page_lets_the_customer_retry_until_the_deadline(product):
    client, _ = guest_checkout(product)
    order = Order.objects.get()
    response = client.get(reverse("payhere_cancel", args=[order.order_number]), follow=True)
    content = response.content.decode()
    assert "You can try again until" in content
    assert reverse("payhere_pay", args=[order.order_number]) in content
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING and order.stock_status == Order.StockStatus.HELD


@pytest.mark.django_db
def test_the_pay_page_after_the_deadline_offers_no_payment(product):
    client, _ = guest_checkout(product)
    order = Order.objects.get()
    Order.objects.filter(pk=order.pk).update(payment_due_at=order.placed_at - timedelta(seconds=1))
    response = client.get(reverse("payhere_pay", args=[order.order_number]))
    assert response.status_code == 302
    assert response["Location"] == reverse("order_confirmation", args=[order.order_number])


@pytest.mark.django_db
def test_checkout_to_a_district_without_delivery_shows_an_error_and_places_nothing(product):
    from apps.orders.models import DeliveryZone

    DeliveryZone.objects.filter(district="Galle").update(is_active=False)
    _, response = guest_checkout(product)
    assert response.status_code == 200
    assert "do not deliver to Galle" in response.content.decode()
    assert not Order.objects.exists()
