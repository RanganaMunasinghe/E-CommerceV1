import pytest
from django.core.files.storage import FileSystemStorage
from django.core.management import call_command

from apps.catalog.models import Category, Product, ProductImage
from apps.orders.models import StockMovement


@pytest.fixture
def media_in_tmp(monkeypatch, tmp_path):
    # Demo images are written through the image field's storage, which is fixed when the
    # app loads, so a MEDIA_ROOT override is not enough. Point the field at a temp folder.
    field = ProductImage._meta.get_field("image")
    monkeypatch.setattr(field, "storage", FileSystemStorage(location=str(tmp_path)))


@pytest.mark.django_db
def test_seed_demo_creates_enough_products_to_show_filters_and_pages(media_in_tmp):
    call_command("seed_demo")
    assert Category.objects.count() == 3
    assert Product.objects.count() >= 30
    assert all(product.sku for product in Product.objects.all())
    assert all(product.images.exists() for product in Product.objects.all())
    assert Product.objects.filter(is_featured=True).exists()
    # Demo data includes out-of-stock and low-stock products, so every stock state can be seen.
    assert Product.objects.filter(stock=0).exists()
    assert Product.objects.filter(stock__gt=0, stock__lte=5).exists()
    assert StockMovement.objects.filter(reason=StockMovement.Reason.INITIAL).count() == Product.objects.count()


@pytest.mark.django_db
def test_seed_demo_run_twice_creates_no_duplicates(media_in_tmp):
    call_command("seed_demo")
    products = Product.objects.count()
    movements = StockMovement.objects.count()
    images = ProductImage.objects.count()
    call_command("seed_demo")
    assert Product.objects.count() == products
    assert Category.objects.count() == 3
    assert StockMovement.objects.count() == movements
    assert ProductImage.objects.count() == images
