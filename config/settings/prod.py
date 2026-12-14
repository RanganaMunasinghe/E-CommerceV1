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
