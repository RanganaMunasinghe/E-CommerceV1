"""Admin API for products and stock: /api/v1/admin/products/ (see
docs/ARCHITECTURE.md, "REST API"). No delete endpoint; every write audited.
"""

import json
from decimal import Decimal

import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.models import ApiKey
from apps.catalog.models import Product
from apps.catalog.tests.helpers import make_category, make_product
from apps.core.models import AuditLog


@pytest.fixture
def tea(db):
    return make_category("Tea", "tea")


@pytest.fixture
def product(tea):
    return make_product(tea, "green-tea", name="Green Tea", price="100.00", units=10)


def auth_header(raw_key):
    return {"HTTP_AUTHORIZATION": f"Api-Key {raw_key}"}


@pytest.mark.django_db
def test_updating_price_requires_products_write_scope(product):
    _, raw_key = ApiKey.generate(name="k", scopes=["products:write"])
    client = Client()
    response = client.patch(
        reverse("admin-api-product-detail", args=[product.slug]),
        data=json.dumps({"price": "150.00"}),
        content_type="application/json",
        **auth_header(raw_key),
    )
    assert response.status_code == 200
    product.refresh_from_db()
    assert product.price == Decimal("150.00")
    assert AuditLog.objects.filter(target_type="Product", action="product.updated").exists()


@pytest.mark.django_db
def test_updating_price_without_scope_is_refused(product):
    _, raw_key = ApiKey.generate(name="k", scopes=["products:read"])
    client = Client()
    response = client.patch(
        reverse("admin-api-product-detail", args=[product.slug]),
        data=json.dumps({"price": "150.00"}),
        content_type="application/json",
        **auth_header(raw_key),
    )
    assert response.status_code == 403
    product.refresh_from_db()
    assert product.price == Decimal("100.00")


@pytest.mark.django_db
def test_deactivating_a_product_through_the_admin_api(product):
    _, raw_key = ApiKey.generate(name="k", scopes=["products:write"])
    client = Client()
    response = client.patch(
        reverse("admin-api-product-detail", args=[product.slug]),
        data=json.dumps({"is_active": False}),
        content_type="application/json",
        **auth_header(raw_key),
    )
    assert response.status_code == 200
    product.refresh_from_db()
    assert product.is_active is False


@pytest.mark.django_db
def test_stock_adjustment_requires_stock_write_scope_and_a_reason(product):
    _, raw_key = ApiKey.generate(name="k", scopes=["stock:write"])
    client = Client()
    response = client.post(
        reverse("admin-api-product-stock-adjustments", args=[product.slug]),
        data=json.dumps({"delta": 5, "reason": "Stocktake correction"}),
        content_type="application/json",
        **auth_header(raw_key),
    )
    assert response.status_code == 201
    product.refresh_from_db()
    assert product.stock == 15
    entry = AuditLog.objects.get(target_type="Product", action="stock.adjusted")
    assert entry.details["reason"] == "Stocktake correction"


@pytest.mark.django_db
def test_stock_adjustment_without_a_reason_is_rejected(product):
    _, raw_key = ApiKey.generate(name="k", scopes=["stock:write"])
    client = Client()
    response = client.post(
        reverse("admin-api-product-stock-adjustments", args=[product.slug]),
        data=json.dumps({"delta": 5, "reason": ""}),
        content_type="application/json",
        **auth_header(raw_key),
    )
    assert response.status_code == 400
    product.refresh_from_db()
    assert product.stock == 10


@pytest.mark.django_db
def test_stock_adjustment_cannot_take_stock_below_zero(product):
    _, raw_key = ApiKey.generate(name="k", scopes=["stock:write"])
    client = Client()
    response = client.post(
        reverse("admin-api-product-stock-adjustments", args=[product.slug]),
        data=json.dumps({"delta": -50, "reason": "Too many"}),
        content_type="application/json",
        **auth_header(raw_key),
    )
    assert response.status_code == 409
    product.refresh_from_db()
    assert product.stock == 10


@pytest.mark.django_db
def test_stock_adjustment_without_scope_is_refused(product):
    _, raw_key = ApiKey.generate(name="k", scopes=["products:write"])
    client = Client()
    response = client.post(
        reverse("admin-api-product-stock-adjustments", args=[product.slug]),
        data=json.dumps({"delta": 5, "reason": "Stocktake"}),
        content_type="application/json",
        **auth_header(raw_key),
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_low_stock_report_requires_reports_read_scope(tea):
    low = make_product(tea, "low-stock", units=2)
    _, raw_key = ApiKey.generate(name="k", scopes=["reports:read"])
    client = Client()
    response = client.get(reverse("admin-api-low-stock"), **auth_header(raw_key))
    assert response.status_code == 200
    slugs = [row["slug"] for row in response.json()]
    assert low.slug in slugs


@pytest.mark.django_db
def test_no_delete_endpoint_exists_for_products(product):
    _, raw_key = ApiKey.generate(name="k", scopes=["products:write"])
    client = Client()
    response = client.delete(
        reverse("admin-api-product-detail", args=[product.slug]), **auth_header(raw_key)
    )
    assert response.status_code == 405
    assert Product.objects.filter(pk=product.pk).exists()
