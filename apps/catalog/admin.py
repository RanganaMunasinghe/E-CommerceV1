from django import forms
from django.contrib import admin
from django.db import transaction

from apps.catalog import stock
from apps.catalog.models import Category, Product, ProductImage


class ProductAdminForm(forms.ModelForm):
    # Not a model field: starting stock is entered once, when the product is created.
    initial_stock = forms.IntegerField(
        min_value=0,
        required=False,
        initial=0,
        help_text="Starting stock. Set once, when the product is created. Later changes need a stock adjustment.",
    )

    class Meta:
        model = Product
        fields = ["category", "name", "slug", "sku", "description", "price", "is_active", "is_featured"]


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 0


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "parent", "slug", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductAdminForm
    list_display = ("name", "sku", "category", "price", "stock", "is_active", "is_featured")
    list_filter = ("is_active", "is_featured", "category")
    search_fields = ("name", "slug", "sku")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("stock",)
    inlines = [ProductImageInline]

    def get_fields(self, request, obj=None):
        base = ["category", "name", "slug", "sku", "description", "price", "is_active", "is_featured"]
        return base + ["initial_stock"] if obj is None else base + ["stock"]

    def has_delete_permission(self, request, obj=None):
        # Products are deactivated, never deleted.
        return False

    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            super().save_model(request, obj, form, change)
            if not change:
                stock.set_initial_stock(obj, form.cleaned_data.get("initial_stock") or 0, user=request.user)


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ("product", "alt_text", "position")
    search_fields = ("product__name", "product__sku")
