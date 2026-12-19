"""Project-wide test setup.

Tests never use the real PayHere credentials from .env and never call
PayHere: every test gets fake merchant values (so signed fake notifications
can be built) and empty Retrieval API credentials (so no lookup is tried
unless a test passes its own fake client).
"""

import importlib

import pytest

FAKE_MERCHANT_ID = "1200000"
FAKE_MERCHANT_SECRET = "test-merchant-secret-not-real"


@pytest.fixture(autouse=True)
def _fake_payhere_settings(settings):
    settings.PAYHERE_SANDBOX = True
    settings.PAYHERE_MERCHANT_ID = FAKE_MERCHANT_ID
    settings.PAYHERE_MERCHANT_SECRET = FAKE_MERCHANT_SECRET
    settings.PAYHERE_APP_ID = ""
    settings.PAYHERE_APP_SECRET = ""
    settings.SITE_URL = "https://shop.example.test"


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """Rate-limit counts live in the cache and every test client shares one
    IP, so each test starts with empty counts."""
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _reseed_rows_for_transactional_tests(request):
    """A transactional test (the PostgreSQL race tests) empties every table
    when it ends, including rows the data migrations created: the 25
    delivery zones and the two staff groups. Re-create them, using the
    migrations' own idempotent functions, before each such test.
    (serialized_rollback=True would be the usual answer, but it clashes with
    the content types Django re-creates after a flush.)"""
    marker = request.node.get_closest_marker("django_db")
    if marker is None or not marker.kwargs.get("transaction"):
        return
    request.getfixturevalue("transactional_db")
    from django.apps import apps

    importlib.import_module("apps.orders.migrations.0004_seed_delivery_zones").create_zones(apps, None)
    importlib.import_module("apps.accounts.migrations.0003_staff_groups").create_groups(apps, None)
