from datetime import timedelta

import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.tests.helpers import make_category, make_product
from apps.orders.models import DeliveryZone, Order

ADDRESS = {
    "full_name": "Nimal Perera",
    "phone": "0771234567",
    "line1": "12 Main Street",
    "city": "Kandy",
    "district": "Kandy",
    "payment_method": "COD",
}


@pytest.fixture
def tea(db):
    return make_category("Tea", "tea")


@pytest.fixture
def product(tea):
    return make_product(tea, "green-tea", name="Green Tea", price="100.00", units=10)


@pytest.fixture
def buyer(db):
    return User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")


def logged_in_client(user):
    client = Client()
    client.force_login(user)
    return client


def add_to_cart(client, product, quantity=1):
    return client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": quantity}, content_type="application/json"
    )


# ---- checkout (POST /api/v1/orders/) ----

@pytest.mark.django_db
def test_signed_in_checkout_via_api_creates_an_order(buyer, product):
    client = logged_in_client(buyer)
    add_to_cart(client, product, 2)
    response = client.post(reverse("api-orders"), ADDRESS, content_type="application/json")
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "PENDING"
    assert body["subtotal"] == "200.00"
    assert body["delivery_fee"] == "450.00"  # Kandy's seeded fee
    assert body["total"] == "650.00"
    assert isinstance(body["total"], str)
    assert body["payment_url"] is None
    assert len(body["items"]) == 1


@pytest.mark.django_db
def test_checkout_via_api_requires_authentication(client, product):
    """The customer order API is signed-in only (see docs/ARCHITECTURE.md,
    "REST API"); guest checkout is the web form, not this endpoint. An
    anonymous call still gets our one error shape, not a bare DRF response."""
    add_to_cart(client, product, 1)
    response = client.post(reverse("api-orders"), ADDRESS, content_type="application/json")
    assert response.status_code in (401, 403)
    body = response.json()
    assert body["code"] in ("not_authenticated", "permission_denied")
    assert "message" in body and "details" in body
    assert not Order.objects.exists()


@pytest.mark.django_db
def test_listing_or_reading_orders_via_api_requires_authentication(client, product):
    assert client.get(reverse("api-orders")).status_code in (401, 403)
    assert client.get(reverse("api-order-detail", args=["ORD-00000000-0001"])).status_code in (401, 403)


@pytest.mark.django_db
def test_checkout_via_api_with_an_empty_cart_returns_409(buyer):
    client = logged_in_client(buyer)
    response = client.post(reverse("api-orders"), ADDRESS, content_type="application/json")
    assert response.status_code == 409
    assert response.json()["code"] == "empty_cart"


@pytest.mark.django_db
def test_checkout_via_api_accepts_payhere_and_holds_stock_for_30_minutes(buyer, product):
    client = logged_in_client(buyer)
    add_to_cart(client, product, 1)
    payload = dict(ADDRESS, payment_method="PAYHERE")
    response = client.post(reverse("api-orders"), payload, content_type="application/json")
    assert response.status_code == 201
    body = response.json()
    assert body["payment_method"] == "PAYHERE"
    assert body["payment_status"] == "UNPAID"
    assert body["payment_url"] == reverse("payhere_pay", args=[body["order_number"]])
    order = Order.objects.get(order_number=body["order_number"])
    assert order.stock_status == Order.StockStatus.HELD
    assert order.payment_due_at == order.placed_at + timedelta(minutes=30)


@pytest.mark.django_db
def test_checkout_via_api_rejects_payhere_when_it_is_not_configured(buyer, product, settings):
    settings.PAYHERE_MERCHANT_SECRET = ""
    client = logged_in_client(buyer)
    add_to_cart(client, product, 1)
    payload = dict(ADDRESS, payment_method="PAYHERE")
    response = client.post(reverse("api-orders"), payload, content_type="application/json")
    assert response.status_code == 400
    assert not Order.objects.exists()


@pytest.mark.django_db
def test_checkout_via_api_refuses_a_district_without_delivery(buyer, product):
    DeliveryZone.objects.filter(district="Kandy").update(is_active=False)
    client = logged_in_client(buyer)
    add_to_cart(client, product, 1)
    response = client.post(reverse("api-orders"), ADDRESS, content_type="application/json")
    assert response.status_code == 409
    assert response.json()["code"] == "delivery_unavailable"
    assert not Order.objects.exists()


# ---- list and detail ----

@pytest.mark.django_db
def test_list_own_orders(buyer, product):
    client = logged_in_client(buyer)
    add_to_cart(client, product, 1)
    client.post(reverse("api-orders"), ADDRESS, content_type="application/json")
    response = client.get(reverse("api-orders"))
    assert response.status_code == 200
    assert len(response.json()) == 1


@pytest.mark.django_db
def test_a_customer_cannot_see_another_customers_order(buyer, product, django_user_model):
    client = logged_in_client(buyer)
    add_to_cart(client, product, 1)
    order_number = client.post(reverse("api-orders"), ADDRESS, content_type="application/json").json()["order_number"]

    other = django_user_model.objects.create_user(email="other@example.com", password="a-strong-pass-123")
    other_client = logged_in_client(other)
    response = other_client.get(reverse("api-order-detail", args=[order_number]))
    assert response.status_code == 404

    own_response = client.get(reverse("api-order-detail", args=[order_number]))
    assert own_response.status_code == 200
