import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.orders.models import StockMovement

# Inline formset fields for the product-image inline (none submitted).
NO_IMAGES = {
    "images-TOTAL_FORMS": "0",
    "images-INITIAL_FORMS": "0",
    "images-MIN_NUM_FORMS": "0",
    "images-MAX_NUM_FORMS": "1000",
}


@pytest.fixture
def staff_client(client, db):
    user = User.objects.create_superuser(email="owner@example.com", password="a-strong-pass-123")
    client.force_login(user)
    return client


@pytest.fixture
def tea(db):
    return Category.objects.create(name="Tea", slug="tea")


@pytest.mark.django_db
def test_admin_add_product_sets_initial_stock_through_the_stock_service(staff_client, tea):
    data = {
        "category": tea.pk,
        "name": "Green Tea",
        "slug": "green-tea",
        "sku": "GT-001",
        "description": "",
        "price": "500.00",
        "is_active": "on",
        "initial_stock": "7",
        **NO_IMAGES,
    }
    response = staff_client.post(reverse("admin:catalog_product_add"), data)
    assert response.status_code == 302
    product = Product.objects.get(slug="green-tea")
    assert product.stock == 7
    movement = StockMovement.objects.get(product=product)
    assert movement.reason == StockMovement.Reason.INITIAL
    assert movement.change == 7


@pytest.mark.django_db
def test_admin_edit_cannot_change_stock(staff_client, tea):
    product = Product.objects.create(category=tea, name="Tea", slug="tea-1", sku="TEA-1", price="100.00", stock=5)
    data = {
        "category": tea.pk,
        "name": "Tea renamed",
        "slug": "tea-1",
        "sku": "TEA-1",
        "description": "",
        "price": "100.00",
        "is_active": "on",
        "stock": "999",
        **NO_IMAGES,
    }
    response = staff_client.post(reverse("admin:catalog_product_change", args=[product.pk]), data)
    assert response.status_code == 302
    product.refresh_from_db()
    assert product.name == "Tea renamed"
    assert product.stock == 5
