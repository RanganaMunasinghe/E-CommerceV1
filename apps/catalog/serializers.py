from decimal import Decimal

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.catalog.availability import availability
from apps.catalog.models import Category, Product, ProductImage


class CategorySerializer(serializers.ModelSerializer):
    parent = serializers.SlugRelatedField(read_only=True, slug_field="slug")

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "parent"]


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ["image", "alt_text", "position"]


class ProductSerializer(serializers.ModelSerializer):
    category = serializers.SlugRelatedField(read_only=True, slug_field="slug")
    price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)
    currency = serializers.SerializerMethodField()
    stock_status = serializers.SerializerMethodField()
    units_left = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id", "name", "slug", "sku", "description", "category", "price", "currency",
            "is_featured", "stock_status", "units_left", "images",
        ]

    # The shop's currency and low-stock threshold come from the view's context (one query per request).
    @extend_schema_field(OpenApiTypes.STR)
    def get_currency(self, product):
        return self.context.get("currency")

    @extend_schema_field(OpenApiTypes.STR)
    def get_stock_status(self, product):
        return availability(product, self.context.get("low_stock_threshold", 5))["state"]

    @extend_schema_field(OpenApiTypes.INT)
    def get_units_left(self, product):
        return availability(product, self.context.get("low_stock_threshold", 5))["units_left"]


class AdminProductUpdateSerializer(serializers.Serializer):
    """Admin API product update: price and active state only (see
    docs/ARCHITECTURE.md, "REST API" - no delete endpoints)."""

    price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one of: price, is_active.")
        return attrs


class StockAdjustmentSerializer(serializers.Serializer):
    delta = serializers.IntegerField()
    reason = serializers.CharField(max_length=200)

    def validate_delta(self, value):
        if value == 0:
            raise serializers.ValidationError("The adjustment cannot be zero.")
        return value
