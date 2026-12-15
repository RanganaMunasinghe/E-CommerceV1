"""Regression tests for a bug found by manual testing: posting the real
product create/edit forms crashed with "TypeError: Object of type Category
is not JSON serializable", because the audit log details dict carried a
Category model instance and a Decimal straight out of form.cleaned_data.
Covers product create/edit with a real uploaded image, and category
create/edit, all as a Shop Manager (see docs/ARCHITECTURE.md, "Staff
dashboard and roles").
"""

import pytest
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.roles import SHOP_MANAGER
from apps.catalog.models import Category, Product, ProductImage
from apps.catalog.tests.helpers import make_category, make_product
from apps.core.models import AuditLog


@pytest.fixture
def shop_manager(db):
    user = User.objects.create_user(email="manager@example.com", password="a-strong-pass-123", is_staff=True)
    user.groups.add(Group.objects.get(name=SHOP_MANAGER))
    return user


@pytest.fixture
def client_as_manager(shop_manager):
    client = Client()
    client.force_login(shop_manager)
    return client


@pytest.fixture
def category(db):
    return make_category("Tea", "tea")


def fake_image(name="photo.jpg"):
    return SimpleUploadedFile(name, b"not-really-a-jpeg-but-good-enough-for-this-test", content_type="image/jpeg")


@pytest.mark.django_db
def test_creating_a_product_with_an_image_does_not_crash_and_is_audited(client_as_manager, category):
    response = client_as_manager.post(
        reverse("dashboard_product_create"),
        {
            "category": category.pk,
            "name": "Green Tea",
            "slug": "green-tea",
            "sku": "TEA-GRN",
            "description": "",
            "price": "250.00",
            "is_active": "on",
            "is_featured": "",
            "initial_stock": "10",
            "images": [fake_image()],
        },
        format="multipart",
    )
    assert response.status_code == 302

    product = Product.objects.get(slug="green-tea")
    assert product.images.count() == 1

    entry = AuditLog.objects.get(target_type="Product", action="product.created")
    assert entry.details["category"] == category.slug
    assert entry.details["price"] == "250.00"
    assert entry.details["name"] == "Green Tea"


@pytest.mark.django_db
def test_editing_a_product_with_a_new_image_does_not_crash_and_is_audited(client_as_manager, category):
    product = make_product(category, "black-tea", name="Black Tea", price="100.00", units=5)
    other_category = make_category("Spices", "spices")

    response = client_as_manager.post(
        reverse("dashboard_product_edit", args=[product.slug]),
        {
            "category": other_category.pk,
            "name": "Black Tea",
            "slug": "black-tea",
            "sku": product.sku,
            "description": "",
            "price": "120.00",
            "is_active": "on",
            "is_featured": "",
            "images": [fake_image("extra.jpg")],
        },
        format="multipart",
    )
    assert response.status_code == 302

    product.refresh_from_db()
    assert product.price == pytest.approx(120.00)
    assert product.category_id == other_category.id
    assert ProductImage.objects.filter(product=product).count() == 1

    entry = AuditLog.objects.get(target_type="Product", action="product.updated")
    assert entry.details["before"]["category"] == category.slug
    assert entry.details["after"]["category"] == other_category.slug
    assert entry.details["after"]["price"] == "120.00"


@pytest.mark.django_db
def test_creating_a_category_does_not_crash_and_is_audited(client_as_manager):
    response = client_as_manager.post(
        reverse("dashboard_category_create"),
        {"name": "Spices", "slug": "spices-2", "parent": "", "is_active": "on"},
    )
    assert response.status_code == 302
    assert Category.objects.filter(slug="spices-2").exists()

    entry = AuditLog.objects.get(target_type="Category", action="category.created")
    assert entry.details == {"name": "Spices", "is_active": True}


@pytest.mark.django_db
def test_editing_a_category_does_not_crash_and_is_audited(client_as_manager, category):
    response = client_as_manager.post(
        reverse("dashboard_category_edit", args=[category.slug]),
        {"name": "Tea & Coffee", "slug": category.slug, "parent": "", "is_active": "on"},
    )
    assert response.status_code == 302
    category.refresh_from_db()
    assert category.name == "Tea & Coffee"

    entry = AuditLog.objects.get(target_type="Category", action="category.updated")
    assert entry.details["before"] == {"name": "Tea", "is_active": True}
    assert entry.details["after"] == {"name": "Tea & Coffee", "is_active": True}
