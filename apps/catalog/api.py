"""Public read-only API. Writes are not offered: every write method returns 405."""

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny

from apps.catalog.filters import ProductFilter
from apps.catalog.models import Category
from apps.catalog.queries import storefront_products, with_images
from apps.catalog.serializers import CategorySerializer, ProductSerializer
from apps.core.models import SiteSettings


class StorefrontPagination(PageNumberPagination):
    page_size = 12


class ShopContextMixin:
    def get_serializer_context(self):
        context = super().get_serializer_context()
        shop = SiteSettings.load()
        context["currency"] = shop.currency
        context["low_stock_threshold"] = shop.low_stock_threshold
        return context


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = CategorySerializer
    permission_classes = [AllowAny]
    lookup_field = "slug"
    pagination_class = None

    def get_queryset(self):
        return Category.objects.filter(is_active=True).select_related("parent").order_by("name")


class ProductViewSet(ShopContextMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = ProductSerializer
    permission_classes = [AllowAny]
    lookup_field = "slug"
    filter_backends = [DjangoFilterBackend]
    filterset_class = ProductFilter
    pagination_class = StorefrontPagination

    def get_queryset(self):
        return with_images(storefront_products())
