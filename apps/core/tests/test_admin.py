import pytest
from django.contrib import admin
from django.test import RequestFactory

from apps.accounts.models import User
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product, ProductImage
from apps.core.models import AuditLog, SiteSettings
from apps.orders.models import Address, Order, OrderItem, StockMovement

ALL_MODELS = [
    SiteSettings,
    AuditLog,
    User,
    Category,
    Product,
    ProductImage,
    Cart,
    CartItem,
    Address,
    Order,
    OrderItem,
    StockMovement,
]

# Records that must change only through services, so admin shows them read-only.
READ_ONLY_MODELS = [AuditLog, Cart, CartItem, Order, OrderItem, StockMovement]


def test_every_model_is_registered_in_admin():
    for model in ALL_MODELS:
        assert admin.site.is_registered(model), f"{model.__name__} is not in admin"


@pytest.mark.django_db
@pytest.mark.parametrize("model", READ_ONLY_MODELS, ids=lambda m: m.__name__)
def test_service_managed_records_are_read_only_in_admin(model, admin_user):
    model_admin = admin.site._registry[model]
    request = RequestFactory().get("/")
    request.user = admin_user
    assert not model_admin.has_add_permission(request)
    assert not model_admin.has_change_permission(request)
    assert not model_admin.has_delete_permission(request)


@pytest.mark.django_db
def test_products_cannot_be_deleted_in_admin(admin_user):
    request = RequestFactory().get("/")
    request.user = admin_user
    assert not admin.site._registry[Product].has_delete_permission(request)
