"""Admin API for products and stock: /api/v1/admin/products/ (see
docs/ARCHITECTURE.md, "REST API"). API-key authenticated only; no delete
endpoint — products are deactivated, never deleted. Every write is
recorded in the audit log.
"""

from decimal import Decimal

from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.authentication import ApiKeyAuthentication
from apps.accounts.permissions import require_scope
from apps.catalog import selectors, services, stock
from apps.catalog.models import Product
from apps.catalog.serializers import AdminProductUpdateSerializer, ProductSerializer, StockAdjustmentSerializer
from apps.core.audit import record_for_api_key
from apps.core.models import SiteSettings


def _error(code, message, details=None, status=409):
    return Response({"code": code, "message": message, "details": details or {}}, status=status)


class AdminProductDetailView(APIView):
    """PATCH: update price and/or is_active. No other field is writable here."""

    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [require_scope("products:write")]

    def patch(self, request, slug):
        product = get_object_or_404(Product, slug=slug)
        serializer = AdminProductUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        before = {"price": str(product.price), "is_active": product.is_active}
        services.update_product(product, serializer.validated_data)

        after = {key: (str(value) if isinstance(value, Decimal) else value) for key, value in serializer.validated_data.items()}
        record_for_api_key(
            request.auth,
            action="product.updated",
            target_type="Product",
            target_id=product.slug,
            details={"before": before, "after": after},
        )
        shop = SiteSettings.load()
        return Response(
            ProductSerializer(product, context={"currency": shop.currency, "low_stock_threshold": shop.low_stock_threshold}).data
        )


class AdminProductStockAdjustmentView(APIView):
    """POST: a manual stock correction, with a required reason."""

    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [require_scope("stock:write")]

    def post(self, request, slug):
        product = get_object_or_404(Product, slug=slug)
        serializer = StockAdjustmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            stock.adjust(product, serializer.validated_data["delta"], note=serializer.validated_data["reason"])
        except stock.InsufficientStock:
            return _error(
                "insufficient_stock",
                "This adjustment would take stock below zero.",
                details={"available": product.stock},
            )

        record_for_api_key(
            request.auth,
            action="stock.adjusted",
            target_type="Product",
            target_id=product.slug,
            details={"delta": serializer.validated_data["delta"], "reason": serializer.validated_data["reason"]},
        )
        return Response({"slug": product.slug, "stock": product.stock}, status=201)


class AdminLowStockReportView(APIView):
    """GET /api/v1/admin/reports/low-stock/"""

    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [require_scope("reports:read")]

    def get(self, request):
        products = selectors.low_stock_products()
        return Response(
            [{"slug": product.slug, "name": product.name, "stock": product.stock} for product in products]
        )
