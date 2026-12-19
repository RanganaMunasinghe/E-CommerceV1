"""Top-level URL routes."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerSplitView
from rest_framework.permissions import AllowAny
from rest_framework.routers import DefaultRouter

from apps.cart.api import CartItemDetailView, CartItemsView, CartView
from apps.catalog.admin_api import AdminLowStockReportView, AdminProductDetailView, AdminProductStockAdjustmentView
from apps.catalog.api import CategoryViewSet, ProductViewSet
from apps.core.security import csp_extend
from apps.orders.admin_api import AdminDailySalesReportView, AdminOrdersView, AdminOrderStatusView
from apps.orders.api import OrderDetailView, OrdersView

# One router for every /api/v1/ endpoint. Each app adds its viewsets here.
api_v1_router = DefaultRouter()
api_v1_router.register("categories", CategoryViewSet, basename="category")
api_v1_router.register("products", ProductViewSet, basename="product")

# Swagger UI loads its files from the jsdelivr CDN. The split view serves its
# start-up script from this site instead of inline, and only this page's CSP
# allows the CDN.
SWAGGER_CDN = "https://cdn.jsdelivr.net"
swagger_ui = csp_extend(script_src=[SWAGGER_CDN], style_src=[SWAGGER_CDN], img_src=[SWAGGER_CDN])(
    SpectacularSwaggerSplitView.as_view(url_name="api-schema", permission_classes=[AllowAny])
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/schema/", SpectacularAPIView.as_view(permission_classes=[AllowAny]), name="api-schema"),
    path(
        "api/v1/docs/",
        swagger_ui,
        name="api-docs",
    ),
    path("api/v1/cart/", CartView.as_view(), name="api-cart"),
    path("api/v1/cart/items/", CartItemsView.as_view(), name="api-cart-items"),
    path("api/v1/cart/items/<int:item_id>/", CartItemDetailView.as_view(), name="api-cart-item-detail"),
    path("api/v1/orders/", OrdersView.as_view(), name="api-orders"),
    path("api/v1/orders/<str:order_number>/", OrderDetailView.as_view(), name="api-order-detail"),
    path("api/v1/admin/orders/", AdminOrdersView.as_view(), name="admin-api-orders"),
    path(
        "api/v1/admin/orders/<str:order_number>/status/",
        AdminOrderStatusView.as_view(),
        name="admin-api-order-status",
    ),
    path("api/v1/admin/products/<slug:slug>/", AdminProductDetailView.as_view(), name="admin-api-product-detail"),
    path(
        "api/v1/admin/products/<slug:slug>/stock-adjustments/",
        AdminProductStockAdjustmentView.as_view(),
        name="admin-api-product-stock-adjustments",
    ),
    path("api/v1/admin/reports/daily-sales/", AdminDailySalesReportView.as_view(), name="admin-api-daily-sales"),
    path("api/v1/admin/reports/low-stock/", AdminLowStockReportView.as_view(), name="admin-api-low-stock"),
    path("api/v1/", include(api_v1_router.urls)),
    path("manage/", include("apps.core.dashboard.urls")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.cart.urls")),
    path("", include("apps.orders.urls")),
    path("", include("apps.payments.urls")),
    path("", include("apps.privacy.urls")),
    path("", include("apps.catalog.urls")),
]

# Local development only: Django serves uploaded product images. In production the
# web server serves /media/ instead (see docs/ARCHITECTURE.md).
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
