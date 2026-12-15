"""Catalog models: categories, products and product images.

Product.stock is changed only through apps/catalog/stock.py.
Catalog imports nothing from other apps except core.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.catalog.validators import IMAGE_EXTENSIONS, validate_image_size
from apps.core.models import TimeStampedModel


class Category(TimeStampedModel):
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="children",
        help_text="Optional parent category, for grouping. Leave empty for a top-level category.",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.parent_id and self.pk and self.parent_id == self.pk:
            raise ValidationError({"parent": "A category cannot be its own parent."})


class Product(TimeStampedModel):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True)
    sku = models.CharField(max_length=64, unique=True, help_text="Stock keeping unit: your own product code.")
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])
    stock = models.PositiveIntegerField(
        default=0,
        help_text="Available units. Changed only through the stock service.",
    )
    is_active = models.BooleanField(default=True, help_text="Inactive products are hidden. Products are never deleted.")
    is_featured = models.BooleanField(default=False, help_text="Shown on the home page.")

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=Q(stock__gte=0), name="product_stock_not_negative"),
            models.CheckConstraint(condition=Q(price__gte=0), name="product_price_not_negative"),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        """Save every field except stock.

        A Product can be loaded, stock can then change in another request, and
        a later save of this object would write back the old number and undo
        that change. Leaving stock out of ordinary saves prevents this. Stock
        changes only through apps/catalog/stock.py.
        """
        if not self._state.adding and kwargs.get("update_fields") is None:
            kwargs["update_fields"] = [
                field.name
                for field in self._meta.concrete_fields
                if not field.primary_key and field.name != "stock"
            ]
        super().save(*args, **kwargs)


class ProductImage(TimeStampedModel):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(
        upload_to="products/",
        validators=[FileExtensionValidator(IMAGE_EXTENSIONS), validate_image_size],
        help_text="JPG, PNG or WebP, 2 MB or smaller.",
    )
    alt_text = models.CharField(max_length=200, blank=True)
    position = models.PositiveSmallIntegerField(default=0, help_text="Display order; lower numbers come first.")

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"Image for {self.product}"
