"""Scope permission for the admin API. Each admin endpoint declares the
scope it needs; a key without that scope gets a plain 403 (see
docs/ARCHITECTURE.md, "REST API")."""

from rest_framework.permissions import BasePermission

from apps.accounts.models import ApiKey


def require_scope(scope):
    """Returns a DRF permission class requiring this scope on request.auth."""

    class HasScope(BasePermission):
        def has_permission(self, request, view):
            api_key = getattr(request, "auth", None)
            return isinstance(api_key, ApiKey) and api_key.is_active and api_key.has_scope(scope)

    HasScope.__name__ = f"HasScope_{scope.replace(':', '_')}"
    return HasScope
