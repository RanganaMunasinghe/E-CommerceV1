"""Session authentication that enforces CSRF for guests too.

DRF's SessionAuthentication only runs the CSRF check when a user is already
logged in: its authenticate() returns early for anonymous requests, before
enforce_csrf() is reached. The cart API must accept guests, so this class
always calls enforce_csrf() first; Django's own CSRF check still skips safe
methods (GET, HEAD, OPTIONS) on its own.
"""

from rest_framework.authentication import SessionAuthentication


class CartSessionAuthentication(SessionAuthentication):
    def authenticate(self, request):
        self.enforce_csrf(request)
        user = getattr(request._request, "user", None)
        if not user or not user.is_authenticated:
            return None
        return (user, None)
