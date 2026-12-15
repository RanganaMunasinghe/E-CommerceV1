"""API-key authentication for the admin API (see docs/ARCHITECTURE.md, "REST
API" and "CSRF and request authentication"). These endpoints never accept a
session cookie: they declare only this authentication class, so Django's
session-based request.user is simply never consulted by DRF here.
"""

from django.utils import timezone
from rest_framework import authentication, exceptions

from apps.accounts.models import ApiKey

KEYWORD = "Api-Key"


class ApiKeyUser:
    """Stands in for request.user when an API key authenticates a request.
    It is never a real Django user and carries no permissions of its own;
    the key's scopes are the only thing that is checked."""

    is_authenticated = True
    is_anonymous = False

    def __str__(self):
        return "api-key"


class ApiKeyAuthentication(authentication.BaseAuthentication):
    """Reads 'Authorization: Api-Key <key>'. Returns (ApiKeyUser(), api_key)
    so views can reach the key itself through request.auth."""

    def authenticate(self, request):
        header = authentication.get_authorization_header(request).decode("utf-8")
        if not header:
            return None
        parts = header.split()
        if len(parts) != 2 or parts[0] != KEYWORD:
            return None

        raw_key = parts[1]
        try:
            api_key = ApiKey.objects.get(key_hash=ApiKey.hash_key(raw_key))
        except ApiKey.DoesNotExist:
            raise exceptions.AuthenticationFailed("Invalid API key.")
        if not api_key.is_active:
            raise exceptions.AuthenticationFailed("This API key has been revoked.")

        ApiKey.objects.filter(pk=api_key.pk).update(last_used_at=timezone.now())
        return (ApiKeyUser(), api_key)

    def authenticate_header(self, request):
        return KEYWORD
