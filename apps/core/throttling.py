"""Rate limits, per client IP address, built on DRF's throttling.

One mechanism for both kinds of view: DRF views list ``CartWriteThrottle``
in ``throttle_classes``; plain Django views (login, registration, password
reset, checkout, guest order lookup) use the ``rate_limit`` decorator, which
runs the same throttle class. Rates live in settings.RATE_LIMITS.

Counts are kept in Django's default cache. Each process has its own
in-memory cache, so production with several worker processes should set
CACHE_URL to a shared cache (see README). Client IPs come from REMOTE_ADDR
unless REST_FRAMEWORK["NUM_PROXIES"] says how many trusted proxies to skip in
X-Forwarded-For; a client-sent X-Forwarded-For is otherwise ignored, so it
cannot be used to dodge a limit.
"""

from functools import wraps

from django.conf import settings
from django.shortcuts import render
from rest_framework.permissions import SAFE_METHODS
from rest_framework.throttling import SimpleRateThrottle


class ScopedIPThrottle(SimpleRateThrottle):
    """Counts requests per scope and client IP. The rate is read from
    settings.RATE_LIMITS on every request, so settings changes apply at once."""

    def __init__(self, scope=None):
        if scope is not None:
            self.scope = scope
        super().__init__()

    def get_rate(self):
        return settings.RATE_LIMITS[self.scope]

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class CartWriteThrottle(ScopedIPThrottle):
    """Cart API changes (add, update, remove). Reading the cart is not limited:
    every page reads it for the cart badge, and reading changes nothing."""

    scope = "cart"

    def allow_request(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return super().allow_request(request, view)


def too_many_requests(request, wait):
    response = render(request, "429.html", status=429)
    if wait is not None:
        response["Retry-After"] = str(max(1, int(wait)))
    return response


def rate_limit(scope, methods=("POST",), when=None):
    """Limit a plain Django view. Only requests using one of ``methods``
    count, and only when ``when(request)`` (if given) is true."""

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.method in methods and (when is None or when(request)):
                throttle = ScopedIPThrottle(scope)
                if not throttle.allow_request(request, None):
                    return too_many_requests(request, throttle.wait())
            return view(request, *args, **kwargs)

        return wrapped

    return decorator
