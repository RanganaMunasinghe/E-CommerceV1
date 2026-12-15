"""The product queries shared by the HTML pages and the API.

Customers only ever see active products in active categories.
"""

from django.db.models import Prefetch

from apps.catalog.models import Product, ProductImage


def storefront_products():
    return Product.objects.filter(is_active=True, category__is_active=True).select_related("category")


def with_images(queryset):
    """Load each product's images in one extra query, not one per product."""
    return queryset.prefetch_related(Prefetch("images", queryset=ProductImage.objects.order_by("position", "id")))
