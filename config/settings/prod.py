"""Production settings.

Everything required must be set in the environment; nothing falls back to a
development value. Email uses SMTP from base.py.
"""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False

# No defaults: the server must name its own hosts and database.
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")
DATABASES = {"default": env.db("DATABASE_URL")}

if "postgresql" not in DATABASES["default"]["ENGINE"]:
    raise ImproperlyConfigured(
        "Production must use PostgreSQL. Set DATABASE_URL to a postgres:// address."
    )

# ---- HTTPS (production only; development keeps working on plain HTTP) ----

SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
# Most hosts end HTTPS at a proxy and pass the request on over HTTP. Set this
# to True only when that proxy always sets X-Forwarded-Proto (and strips any
# value sent by the client); otherwise Django cannot tell the request was
# HTTPS and SECURE_SSL_REDIRECT would redirect forever.
if env.bool("DJANGO_BEHIND_HTTPS_PROXY", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# HSTS: browsers refuse plain HTTP for this long once they have seen the site.
# Hard to undo, so subdomains and preload are opt-in per shop.
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=30 * 24 * 60 * 60)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = env.bool("DJANGO_SECURE_HSTS_PRELOAD", default=False)

# Cookies: sent over HTTPS only, hidden from JavaScript, not sent on
# cross-site sub-requests. Lax (not Strict) keeps the customer signed in when
# PayHere sends the browser back to the return or cancel page. The site's own
# JavaScript reads the CSRF token from the page, never from the cookie.
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"

# PayHere's notify, return and cancel URLs are built from SITE_URL. Over plain
# HTTP the redirect above would turn PayHere's notification POST into a GET
# and lose it, so production refuses to start without an https:// SITE_URL.
if SECURE_SSL_REDIRECT and not SITE_URL.startswith("https://"):  # noqa: F405
    raise ImproperlyConfigured("Production needs SITE_URL to start with https://.")
