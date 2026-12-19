"""Content-Security-Policy header (Django 5.2 has no built-in CSP; it arrives in 6.0).

The policy comes from settings.CSP_DIRECTIVES. Each request gets a fresh
nonce, available to templates as ``request.csp_nonce``; an inline <script>
runs only if it carries that nonce. The other security headers
(X-Content-Type-Options, Referrer-Policy, X-Frame-Options, HSTS) are set by
Django's own SecurityMiddleware and XFrameOptionsMiddleware from settings.

A view that needs more (the Swagger UI loads from a CDN) is wrapped in
``csp_extend``, which adds sources for that response only.
"""

import secrets
from functools import wraps

from django.conf import settings

HEADER = "Content-Security-Policy"
REPORT_ONLY_HEADER = "Content-Security-Policy-Report-Only"


def build_policy(directives, nonce=None, extra=None):
    merged = {name: list(sources) for name, sources in directives.items()}
    for name, sources in (extra or {}).items():
        merged.setdefault(name, []).extend(sources)
    if nonce:
        merged.setdefault("script-src", []).append(f"'nonce-{nonce}'")
    return "; ".join(f"{name} {' '.join(sources)}".strip() for name, sources in merged.items())


class ContentSecurityPolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.csp_nonce = secrets.token_urlsafe(16)
        response = self.get_response(request)
        header = REPORT_ONLY_HEADER if getattr(settings, "CSP_REPORT_ONLY", False) else HEADER
        if header not in response:
            response[header] = build_policy(
                settings.CSP_DIRECTIVES, request.csp_nonce, getattr(response, "csp_extra", None)
            )
        return response


def csp_extend(**extra):
    """Add sources to this view's policy, e.g. csp_extend(script_src=["https://cdn.example"])."""
    directives = {name.replace("_", "-"): list(sources) for name, sources in extra.items()}

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            response = view(request, *args, **kwargs)
            response.csp_extra = directives
            return response

        return wrapped

    return decorator
