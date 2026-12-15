"""Small builders for catalog tests. Stock goes through the stock service, as in the app."""

from decimal import Decimal

from apps.catalog import stock
from apps.catalog.models import Category, Product


def make_category(name="Tea", slug="tea", **extra):
    return Category.objects.create(name=name, slug=slug, **extra)


def make_product(category, slug, *, price="100.00", units=5, sku=None, name=None, description="", **extra):
    product = Product.objects.create(
        category=category,
        name=name or slug.replace("-", " ").title(),
        slug=slug,
        sku=sku or f"SKU-{slug}",
        description=description,
        price=Decimal(price),
        **extra,
    )
    stock.set_initial_stock(product, units)
    return product
