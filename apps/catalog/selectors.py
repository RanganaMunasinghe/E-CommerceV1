"""Read-only product and category queries for the staff dashboard and the
admin API. Unlike apps/catalog/queries.py (storefront, active items only),
these also show inactive items, since staff manage those too.
"""

from apps.catalog.models import Category, Product
from apps.core.models import SiteSettings


def all_products():
    return Product.objects.select_related("category").order_by("name")


def all_categories():
    return Category.objects.select_related("parent").order_by("name")


def low_stock_products(threshold=None):
    threshold = SiteSettings.load().low_stock_threshold if threshold is None else threshold
    return Product.objects.filter(is_active=True, stock__lte=threshold).order_by("stock")
