import pytest
from django.urls import reverse

from apps.catalog.models import Product
from apps.core.models import SiteSettings
from apps.catalog.tests.helpers import make_category, make_product
from apps.orders.models import StockMovement


@pytest.fixture
def tea(db):
    return make_category("Tea", "tea")


@pytest.mark.django_db
def test_product_list_api_is_public_and_paginated(client, tea):
    for i in range(14):
        make_product(tea, f"api-{i:02d}", price=str(100 + i))
    body = client.get(reverse("product-list")).json()
    assert body["count"] == 14
    assert len(body["results"]) == 12
    assert body["next"] is not None


@pytest.mark.django_db
def test_product_detail_api_includes_price_currency_stock_and_images(client, tea):
    product = make_product(tea, "green-tea", name="Green Tea", price="650.50", units=3, description="Fresh")
    body = client.get(reverse("product-detail", args=[product.slug])).json()
    assert body["name"] == "Green Tea"
    assert body["price"] == "650.50"  # money as a string, never a float
    assert body["currency"] == "LKR"
    assert body["category"] == "tea"
    assert body["stock_status"] == "low_stock"
    assert body["units_left"] == 3
    assert body["images"] == []


@pytest.mark.django_db
def test_api_hides_inactive_products_and_categories(client, tea):
    make_product(tea, "hidden", is_active=False)
    make_category("Old", "old", is_active=False)
    assert client.get(reverse("product-detail", args=["hidden"])).status_code == 404
    slugs = [c["slug"] for c in client.get(reverse("category-list")).json()]
    assert slugs == ["tea"]


@pytest.mark.django_db
def test_api_filters_return_the_same_products_as_the_html_pages(client, tea):
    for i in range(20):
        make_product(tea, f"same-{i:02d}", name=f"Same {i:02d}", price=str(20 + i * 10), units=i % 3)
    params = {"min_price": "50", "in_stock": "true", "sort": "price_desc"}
    html_items = [p.slug for p in client.get(reverse("product_list"), params).context["page_obj"]]
    api_items = [p["slug"] for p in client.get(reverse("product-list"), params).json()["results"]]
    assert html_items == api_items
    assert len(api_items) == 11  # 20 products, 11 match min_price=50 and in stock


@pytest.mark.django_db
def test_api_rejects_every_write(client, tea):
    product = make_product(tea, "readonly", units=5)
    movements = StockMovement.objects.count()
    url = reverse("product-detail", args=[product.slug])
    for method in (client.post, client.put, client.patch, client.delete):
        response = method(url, {"price": "1.00", "stock": 999}, content_type="application/json")
        assert response.status_code == 405
        assert response.json()["code"] == "method_not_allowed"
    assert client.post(reverse("product-list"), {}, content_type="application/json").status_code == 405
    assert Product.objects.get(pk=product.pk).stock == 5
    assert StockMovement.objects.count() == movements


@pytest.mark.django_db
def test_api_errors_use_one_shape(client, tea):
    missing = client.get(reverse("product-detail", args=["no-such-product"]))
    assert missing.status_code == 404
    body = missing.json()
    assert body["code"] == "not_found"
    assert isinstance(body["message"], str) and body["message"]
    assert body["details"] == {}

    bad_filter = client.get(reverse("product-list"), {"min_price": "abc"})
    assert bad_filter.status_code == 400
    body = bad_filter.json()
    assert set(body) == {"code", "message", "details"}
    assert body["code"] == "validation_error"
    assert "min_price" in body["details"]


@pytest.mark.django_db
def test_api_query_count_stays_bounded(client, tea, django_assert_max_num_queries):
    for i in range(12):
        make_product(tea, f"q-{i:02d}", units=2)
    SiteSettings.load()
    with django_assert_max_num_queries(8):
        response = client.get(reverse("product-list"))
    assert response.status_code == 200


@pytest.mark.django_db
def test_swagger_ui_and_schema_are_served(client):
    docs = client.get("/api/v1/docs/")
    assert docs.status_code == 200
    assert b"swagger" in docs.content.lower()
    schema = client.get("/api/v1/schema/")
    assert schema.status_code == 200
    assert b"/api/v1/products/" in schema.content
