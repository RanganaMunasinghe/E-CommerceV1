"""Settings shared by every environment.

Values come from environment variables or from a .env file in the project
root (see .env.example). No secret is written in this file.
"""

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parents[2]

env = environ.Env()
# Real environment variables take priority over the .env file.
environ.Env.read_env(BASE_DIR / ".env")

# No default: Django refuses to start without a secret key.
SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = False  # development settings switch this on
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["127.0.0.1", "localhost"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "apps.core",
    "apps.accounts",
    "apps.catalog",
    "apps.cart",
    "apps.orders",
    "apps.payments",
    "apps.privacy",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.security.ContentSecurityPolicyMiddleware",
]

# ---- Security headers (every environment; HTTPS-only settings are in prod.py) ----
SECURE_CONTENT_TYPE_NOSNIFF = True  # X-Content-Type-Options: nosniff
# Sends only the origin (never the path, which can hold an order number) to
# other sites. Not "same-origin": PayHere may check where its checkout form
# was posted from, and "same-origin" would send it no Referer at all.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"  # older browsers; modern ones use frame-ancestors below

# Content-Security-Policy, built by apps.core.security. Inline <script> needs
# the per-request nonce. Inline styles are allowed (the brand colour and a few
# style attributes); inline style cannot run code.
CSP_DIRECTIVES = {
    "default-src": ["'self'"],
    "script-src": ["'self'"],
    "style-src": ["'self'", "'unsafe-inline'"],
    "img-src": ["'self'", "data:"],
    "font-src": ["'self'"],
    "connect-src": ["'self'"],
    "object-src": ["'none'"],
    "base-uri": ["'self'"],
    "frame-ancestors": ["'none'"],
    # The PayHere pay page posts its form to PayHere (sandbox and live).
    "form-action": ["'self'", "https://sandbox.payhere.lk", "https://www.payhere.lk"],
}
# True sends Content-Security-Policy-Report-Only instead, to trial a policy change.
CSP_REPORT_ONLY = env.bool("CSP_REPORT_ONLY", default=False)

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.site_settings",
                "apps.privacy.context_processors.consent_banner",
            ],
        },
    },
]

# SQLite when DATABASE_URL is not set (local development).
# Set DATABASE_URL to a postgres:// address for PostgreSQL.
_database_url = env("DATABASE_URL", default="")
if _database_url:
    DATABASES = {"default": env.db("DATABASE_URL")}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_USER_MODEL = "accounts.User"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "profile"
LOGOUT_REDIRECT_URL = "home"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Colombo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Email. Development overrides the backend to print to the console.
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env("EMAIL_HOST", default="")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="webmaster@localhost")

# Store defaults. SiteSettings copies these the first time it is created.
SITE_NAME = env("SITE_NAME", default="My Shop")
SITE_URL = env("SITE_URL", default="http://127.0.0.1:8000")
CURRENCY = env("CURRENCY", default="LKR")

# How long a cart reservation holds stock before it may be released. Refreshed by cart activity.
CART_RESERVATION_MINUTES = env.int("CART_RESERVATION_MINUTES", default=15)

# PayHere (see docs/ARCHITECTURE.md, "PayHere"). Values come from .env only.
# PayHere stays hidden at checkout until the merchant ID and secret are set.
PAYHERE_SANDBOX = env.bool("PAYHERE_SANDBOX", default=True)
PAYHERE_MERCHANT_ID = env("PAYHERE_MERCHANT_ID", default="")
PAYHERE_MERCHANT_SECRET = env("PAYHERE_MERCHANT_SECRET", default="")
# Retrieval API (payment lookup at expiry). Empty means the lookup is skipped.
PAYHERE_APP_ID = env("PAYHERE_APP_ID", default="")
PAYHERE_APP_SECRET = env("PAYHERE_APP_SECRET", default="")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.core.api.exception_handler",
    # Trusted proxies in front of the site. 0 = use REMOTE_ADDR and ignore
    # X-Forwarded-For (a client could fake it to dodge rate limits). Set to 1
    # behind one proxy that appends the real client address.
    "NUM_PROXIES": env.int("DJANGO_NUM_PROXIES", default=0),
}

# Rate limits per client IP (apps/core/throttling.py). DRF rate format:
# "<number>/<sec|min|hour|day>". A blocked request gets HTTP 429.
RATE_LIMITS = {
    "login": "10/min",  # login form submissions
    "register": "5/hour",  # account creations
    "password_reset": "5/hour",  # reset-email requests
    "checkout": "10/min",  # order submissions
    "cart": "60/min",  # cart API add, update and remove (reading is not limited)
    "guest_lookup": "10/min",  # order-number-plus-email lookups
}

# The default cache holds rate-limit counts. In-memory unless CACHE_URL is set,
# e.g. dbcache://rate_limit_cache (then run createcachetable) or a Redis URL.
CACHES = {"default": env.cache("CACHE_URL", default="locmemcache://")}

SPECTACULAR_SETTINGS = {
    "TITLE": "ecommerce-django API",
    "DESCRIPTION": "Versioned REST API for one shop installation.",
    "VERSION": "1",
    "SERVE_INCLUDE_SCHEMA": False,
}
