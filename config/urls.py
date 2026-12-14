"""Top-level URL routes."""

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView
from rest_framework.permissions import AllowAny
from rest_framework.routers import DefaultRouter

# One router for every /api/v1/ endpoint. Each app registers its viewsets
# here in its own phase. Phase 1 registers none.
api_v1_router = DefaultRouter()

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/schema/", SpectacularAPIView.as_view(permission_classes=[AllowAny]), name="api-schema"),
    path("api/v1/", include(api_v1_router.urls)),
    path("", include("apps.core.urls")),
]
