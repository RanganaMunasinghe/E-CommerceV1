"""Top-level URL routes."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny
from rest_framework.routers import DefaultRouter

from apps.cart.api import CartItemDetailView, CartItemsView, CartView
from apps.catalog.api import CategoryViewSet, ProductViewSet
from apps.orders.api import OrderDetailView, OrdersView

# One router for every /api/v1/ endpoint. Each app adds its viewsets here.
api_v1_router = DefaultRouter()
api_v1_router.register("categories", CategoryViewSet, basename="category")
api_v1_router.register("products", ProductViewSet, basename="product")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/schema/", SpectacularAPIView.as_view(permission_classes=[AllowAny]), name="api-schema"),
    path(
        "api/v1/docs/",
        SpectacularSwaggerView.as_view(url_name="api-schema", permission_classes=[AllowAny]),
        name="api-docs",
    ),
    path("api/v1/cart/", CartView.as_view(), name="api-cart"),
    path("api/v1/cart/items/", CartItemsView.as_view(), name="api-cart-items"),
    path("api/v1/cart/items/<int:item_id>/", CartItemDetailView.as_view(), name="api-cart-item-detail"),
    path("api/v1/orders/", OrdersView.as_view(), name="api-orders"),
    path("api/v1/orders/<str:order_number>/", OrderDetailView.as_view(), name="api-order-detail"),
    path("api/v1/", include(api_v1_router.urls)),
    path("", include("apps.accounts.urls")),
    path("", include("apps.cart.urls")),
    path("", include("apps.orders.urls")),
    path("", include("apps.catalog.urls")),
]

# Local development only: Django serves uploaded product images. In production the
# web server serves /media/ instead (see docs/ARCHITECTURE.md).
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
