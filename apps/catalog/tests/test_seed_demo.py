import pytest
from django.core.management import call_command

from apps.catalog.models import Category, Product
from apps.orders.models import StockMovement


@pytest.mark.django_db
def test_seed_demo_creates_three_categories_and_twelve_stocked_products():
    call_command("seed_demo")
    assert Category.objects.count() == 3
    assert Product.objects.count() >= 12
    assert all(product.stock > 0 for product in Product.objects.all())
    assert all(product.sku for product in Product.objects.all())
    assert StockMovement.objects.filter(reason=StockMovement.Reason.INITIAL).count() == Product.objects.count()


@pytest.mark.django_db
def test_seed_demo_run_twice_creates_no_duplicates():
    call_command("seed_demo")
    products = Product.objects.count()
    movements = StockMovement.objects.count()
    call_command("seed_demo")
    assert Product.objects.count() == products
    assert Category.objects.count() == 3
    assert StockMovement.objects.count() == movements
