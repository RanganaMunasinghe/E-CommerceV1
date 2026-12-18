"""Admin API for orders: /api/v1/admin/orders/ (see docs/ARCHITECTURE.md,
"REST API"). API-key authenticated only; every write is audited.
"""

import json

import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.models import ApiKey, User
from apps.cart import services as cart_services
from apps.cart.models import Cart
from apps.catalog.tests.helpers import make_category, make_product
from apps.core.models import AuditLog
from apps.orders import services
from apps.orders.models import Order

ADDRESS = {
    "full_name": "Nimal Perera",
    "phone": "0771234567",
    "line1": "12 Main Street",
    "line2": "",
    "city": "Kandy",
    "district": "Kandy",
}


@pytest.fixture
def tea(db):
    return make_category("Tea", "tea")


@pytest.fixture
def product(tea):
    return make_product(tea, "green-tea", name="Green Tea", price="100.00", units=10)


@pytest.fixture
def order(product):
    cart = Cart.objects.create(session_key="guest-session")
    cart_services.add_item(cart, product.id, 2)
    return services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")


def auth_header(raw_key):
    return {"HTTP_AUTHORIZATION": f"Api-Key {raw_key}"}


@pytest.mark.django_db
def test_listing_orders_requires_orders_read_scope(order):
    _, raw_key = ApiKey.generate(name="k", scopes=["orders:read"])
    client = Client()
    response = client.get(reverse("admin-api-orders"), **auth_header(raw_key))
    assert response.status_code == 200
    numbers = [row["order_number"] for row in response.json()]
    assert order.order_number in numbers


@pytest.mark.django_db
def test_listing_orders_without_scope_is_refused(order):
    _, raw_key = ApiKey.generate(name="k", scopes=["stock:write"])
    client = Client()
    response = client.get(reverse("admin-api-orders"), **auth_header(raw_key))
    assert response.status_code == 403


@pytest.mark.django_db
def test_no_api_key_is_refused():
    client = Client()
    response = client.get(reverse("admin-api-orders"))
    assert response.status_code in (401, 403)


@pytest.mark.django_db
def test_a_revoked_key_is_refused(order):
    api_key, raw_key = ApiKey.generate(name="k", scopes=["orders:read"])
    api_key.revoke()
    client = Client()
    response = client.get(reverse("admin-api-orders"), **auth_header(raw_key))
    assert response.status_code == 401


@pytest.mark.django_db
def test_a_logged_in_staff_session_cookie_is_refused(order):
    staff = User.objects.create_user(email="staff@example.com", password="a-strong-pass-123", is_staff=True)
    client = Client()
    client.force_login(staff)
    response = client.get(reverse("admin-api-orders"))
    assert response.status_code in (401, 403)


@pytest.mark.django_db
def test_updating_order_status_writes_an_audit_entry(order):
    _, raw_key = ApiKey.generate(name="Order bot", scopes=["orders:write"])
    client = Client()
    response = client.patch(
        reverse("admin-api-order-status", args=[order.order_number]),
        data=json.dumps({"status": "PROCESSING"}),
        content_type="application/json",
        **auth_header(raw_key),
    )
    assert response.status_code == 200
    order.refresh_from_db()
    assert order.status == Order.Status.PROCESSING

    entry = AuditLog.objects.get(target_type="Order", target_id=order.order_number)
    assert entry.action == "order.status_changed"
    assert entry.api_key_identifier


@pytest.mark.django_db
def test_an_illegal_transition_is_rejected_with_the_standard_error_shape(order):
    _, raw_key = ApiKey.generate(name="Order bot", scopes=["orders:write"])
    client = Client()
    response = client.patch(
        reverse("admin-api-order-status", args=[order.order_number]),
        data=json.dumps({"status": "DELIVERED"}),
        content_type="application/json",
        **auth_header(raw_key),
    )
    assert response.status_code == 409
    body = response.json()
    assert set(body.keys()) == {"code", "message", "details"}
    assert body["code"] == "invalid_transition"


@pytest.mark.django_db
def test_cancelling_through_the_admin_api_releases_stock_and_is_audited(order, product):
    _, raw_key = ApiKey.generate(name="Order bot", scopes=["orders:write"])
    client = Client()
    response = client.patch(
        reverse("admin-api-order-status", args=[order.order_number]),
        data=json.dumps({"status": "CANCELLED"}),
        content_type="application/json",
        **auth_header(raw_key),
    )
    assert response.status_code == 200
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED
    assert order.cancel_reason == Order.CancelReason.STAFF
    product.refresh_from_db()
    assert product.stock == 10
    assert AuditLog.objects.filter(target_type="Order", action="order.status_changed").exists()


@pytest.mark.django_db
def test_writing_with_a_read_only_scope_is_refused(order):
    _, raw_key = ApiKey.generate(name="k", scopes=["orders:read"])
    client = Client()
    response = client.patch(
        reverse("admin-api-order-status", args=[order.order_number]),
        data=json.dumps({"status": "PROCESSING"}),
        content_type="application/json",
        **auth_header(raw_key),
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_daily_sales_report_requires_reports_read_scope(order):
    _, raw_key = ApiKey.generate(name="k", scopes=["reports:read"])
    client = Client()
    response = client.get(
        reverse("admin-api-daily-sales"), {"date": order.placed_at.date().isoformat()}, **auth_header(raw_key)
    )
    assert response.status_code == 200
    body = response.json()
    assert body["order_count"] == 1
    assert body["revenue"] == "650.00"  # 200.00 of goods plus Kandy's 450.00 delivery


@pytest.mark.django_db
def test_no_delete_endpoint_exists_for_orders(order):
    # Uses the scope AdminOrdersView actually requires (orders:read), so the
    # response reflects the missing DELETE handler, not a scope mismatch.
    _, raw_key = ApiKey.generate(name="k", scopes=["orders:read"])
    client = Client()
    response = client.delete(reverse("admin-api-orders"), **auth_header(raw_key))
    assert response.status_code == 405
