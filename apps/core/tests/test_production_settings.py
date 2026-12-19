"""Production-only HTTPS and cookie settings, and that development keeps working on plain HTTP."""

import importlib

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse

from apps.accounts.models import User

PROD_ENV = {
    "DJANGO_SECRET_KEY": "test-only-" + "x" * 50,
    "DATABASE_URL": "postgres://user:pass@localhost:5432/shop",
    "DJANGO_ALLOWED_HOSTS": "shop.example.com",
    "SITE_URL": "https://shop.example.com",
}
OPTIONAL_ENV = [
    "DJANGO_BEHIND_HTTPS_PROXY", "DJANGO_SECURE_SSL_REDIRECT", "DJANGO_SECURE_HSTS_SECONDS",
    "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", "DJANGO_SECURE_HSTS_PRELOAD",
]


@pytest.fixture
def load_prod(monkeypatch):
    """Import config.settings.prod afresh under a given environment. The live
    Django settings are not touched: only the module's values are read."""

    def load(**env):
        for name in OPTIONAL_ENV:
            monkeypatch.delenv(name, raising=False)
        for name, value in {**PROD_ENV, **env}.items():
            monkeypatch.setenv(name, value)
        importlib.reload(importlib.import_module("config.settings.base"))
        return importlib.reload(importlib.import_module("config.settings.prod"))

    yield load
    monkeypatch.undo()
    importlib.reload(importlib.import_module("config.settings.base"))


def test_production_uses_secure_cookies_https_and_hsts(load_prod):
    prod = load_prod()
    assert prod.DEBUG is False
    assert prod.SESSION_COOKIE_SECURE and prod.SESSION_COOKIE_HTTPONLY and prod.SESSION_COOKIE_SAMESITE == "Lax"
    assert prod.CSRF_COOKIE_SECURE and prod.CSRF_COOKIE_HTTPONLY and prod.CSRF_COOKIE_SAMESITE == "Lax"
    assert prod.SECURE_SSL_REDIRECT is True
    assert prod.SECURE_HSTS_SECONDS == 30 * 24 * 60 * 60
    assert prod.SECURE_HSTS_INCLUDE_SUBDOMAINS is False and prod.SECURE_HSTS_PRELOAD is False
    assert not hasattr(prod, "SECURE_PROXY_SSL_HEADER")


def test_production_trusts_the_proxy_header_only_when_told(load_prod):
    prod = load_prod(DJANGO_BEHIND_HTTPS_PROXY="True")
    assert prod.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")


def test_production_hsts_options_come_from_the_environment(load_prod):
    prod = load_prod(
        DJANGO_SECURE_HSTS_SECONDS="31536000", DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS="True", DJANGO_SECURE_HSTS_PRELOAD="True"
    )
    assert prod.SECURE_HSTS_SECONDS == 31536000
    assert prod.SECURE_HSTS_INCLUDE_SUBDOMAINS and prod.SECURE_HSTS_PRELOAD


def test_production_refuses_a_plain_http_site_url(load_prod):
    with pytest.raises(ImproperlyConfigured, match="https://"):
        load_prod(SITE_URL="http://shop.example.com")


def test_development_settings_stay_on_plain_http():
    dev = importlib.import_module("config.settings.dev")
    assert getattr(dev, "SESSION_COOKIE_SECURE", False) is False
    assert getattr(dev, "CSRF_COOKIE_SECURE", False) is False
    assert getattr(dev, "SECURE_SSL_REDIRECT", False) is False
    assert getattr(dev, "SECURE_HSTS_SECONDS", 0) == 0


# ---- the flags as a browser sees them ----

def login(client):
    User.objects.create_user(email="c@example.com", password="a-strong-pass-123")
    client.get(reverse("login"))
    return client.post(reverse("login"), {"username": "c@example.com", "password": "a-strong-pass-123"})


@pytest.mark.django_db
def test_cookies_carry_secure_httponly_and_samesite_with_production_values(client, settings, load_prod):
    prod = load_prod()
    for name in ("SESSION_COOKIE_SECURE", "SESSION_COOKIE_HTTPONLY", "SESSION_COOKIE_SAMESITE",
                 "CSRF_COOKIE_SECURE", "CSRF_COOKIE_HTTPONLY", "CSRF_COOKIE_SAMESITE"):
        setattr(settings, name, getattr(prod, name))
    response = login(client)
    assert response.status_code == 302
    session = response.cookies[settings.SESSION_COOKIE_NAME]
    assert session["secure"] and session["httponly"] and session["samesite"] == "Lax"
    csrf = client.cookies[settings.CSRF_COOKIE_NAME]
    assert csrf["secure"] and csrf["httponly"] and csrf["samesite"] == "Lax"


@pytest.mark.django_db
def test_development_session_cookie_works_on_plain_http(client):
    response = login(client)
    assert response.status_code == 302
    assert not response.cookies["sessionid"]["secure"]
    assert client.get(reverse("profile")).status_code == 200


@pytest.mark.django_db
def test_ssl_redirect_and_hsts_with_production_values(client, settings):
    settings.SECURE_SSL_REDIRECT = True
    settings.SECURE_HSTS_SECONDS = 30 * 24 * 60 * 60
    plain = client.get(reverse("home"))
    assert plain.status_code == 301 and plain.url.startswith("https://")
    secure = client.get(reverse("home"), secure=True)
    assert secure.status_code == 200
    assert secure["Strict-Transport-Security"] == "max-age=2592000"


@pytest.mark.django_db
def test_no_hsts_header_in_development(client):
    assert "Strict-Transport-Security" not in client.get(reverse("home"), secure=True)
