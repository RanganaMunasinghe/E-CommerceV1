"""Product and category write operations for the staff dashboard and the
admin API. Nothing here deletes a product or a category: deactivate instead
(see docs/ARCHITECTURE.md, "Data rules").
"""

from django.db import transaction

from apps.catalog import stock
from apps.catalog.models import Category, Product, ProductImage


def create_category(data):
    return Category.objects.create(**data)


def update_category(category, data):
    for field, value in data.items():
        setattr(category, field, value)
    category.save()
    return category


def set_category_active(category, *, is_active):
    category.is_active = is_active
    category.save(update_fields=["is_active", "updated_at"])
    return category


def create_product(data, *, initial_stock=0, user=None):
    with transaction.atomic():
        product = Product.objects.create(**data)
        stock.set_initial_stock(product, initial_stock, user=user)
    return product


def update_product(product, data):
    for field, value in data.items():
        setattr(product, field, value)
    product.save()
    return product


def set_product_active(product, *, is_active):
    product.is_active = is_active
    product.save(update_fields=["is_active", "updated_at"])
    return product


def add_product_images(product, files):
    """Attach uploaded files as ProductImage rows, in the order given,
    placed after any images the product already has."""
    position = product.images.count()
    images = []
    for index, image_file in enumerate(files):
        images.append(
            ProductImage.objects.create(product=product, image=image_file, position=position + index)
        )
    return images
