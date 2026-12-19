"""Rate limits: allowed up to the limit, then HTTP 429 with Retry-After."""

import pytest
from django.conf import settings as django_settings
from django.urls import reverse

from apps.catalog.tests.helpers import make_category, make_product

TIGHT = {name: "2/min" for name in django_settings.RATE_LIMITS}


@pytest.fixture
def tight_limits(settings):
    settings.RATE_LIMITS = dict(TIGHT)
    return settings


def assert_blocked(response):
    assert response.status_code == 429
    assert int(response["Retry-After"]) >= 1


def test_configured_limits():
    assert django_settings.RATE_LIMITS == {
        "login": "10/min",
        "register": "5/hour",
        "password_reset": "5/hour",
        "checkout": "10/min",
        "cart": "60/min",
        "guest_lookup": "10/min",
    }


# ---- plain Django views ----

FORM_POSTS = [
    ("login", {"username": "nobody@example.com", "password": "wrong-password"}),
    ("register", {"email": "not-an-email"}),
    ("password_reset", {"email": "nobody@example.com"}),
    ("checkout", {}),
]


@pytest.mark.django_db
@pytest.mark.parametrize("name,data", FORM_POSTS, ids=[n for n, _ in FORM_POSTS])
def test_form_posts_are_limited(client, tight_limits, name, data):
    for _ in range(2):
        assert client.post(reverse(name), data).status_code != 429
    blocked = client.post(reverse(name), data)
    assert_blocked(blocked)
    assert "Too many requests" in blocked.content.decode()


@pytest.mark.django_db
@pytest.mark.parametrize("name", ["login", "register", "password_reset"])
def test_viewing_a_form_page_is_not_counted(client, tight_limits, name):
    for _ in range(5):
        assert client.get(reverse(name)).status_code == 200


@pytest.mark.django_db
def test_guest_lookups_are_limited_but_the_empty_page_is_not(client, tight_limits):
    url = reverse("guest_order_lookup")
    for _ in range(5):
        assert client.get(url).status_code == 200
    query = {"order_number": "ORD-1", "email": "a@example.com"}
    for _ in range(2):
        assert client.get(url, query).status_code == 200
    assert_blocked(client.get(url, query))


@pytest.mark.django_db
def test_limits_are_per_scope(client, tight_limits):
    for _ in range(3):
        client.post(reverse("login"), {"username": "x@example.com", "password": "x"})
    assert client.post(reverse("password_reset"), {"email": "x@example.com"}).status_code != 429


@pytest.mark.django_db
def test_limits_are_per_client_ip(client, tight_limits):
    for _ in range(3):
        client.post(reverse("login"), {}, REMOTE_ADDR="10.0.0.1")
    assert_blocked(client.post(reverse("login"), {}, REMOTE_ADDR="10.0.0.1"))
    assert client.post(reverse("login"), {}, REMOTE_ADDR="10.0.0.2").status_code == 200


@pytest.mark.django_db
def test_a_faked_forwarded_for_header_does_not_dodge_the_limit(client, tight_limits):
    for i in range(3):
        response = client.post(reverse("login"), {}, HTTP_X_FORWARDED_FOR=f"203.0.113.{i}")
    assert_blocked(response)


@pytest.mark.django_db
def test_behind_one_trusted_proxy_the_forwarded_client_ip_is_used(client, tight_limits):
    tight_limits.REST_FRAMEWORK = {**django_settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
    for _ in range(3):
        client.post(reverse("login"), {}, HTTP_X_FORWARDED_FOR="203.0.113.7")
    assert_blocked(client.post(reverse("login"), {}, HTTP_X_FORWARDED_FOR="203.0.113.7"))
    assert client.post(reverse("login"), {}, HTTP_X_FORWARDED_FOR="203.0.113.8").status_code == 200


# ---- cart API ----

@pytest.fixture
def product(db):
    return make_product(make_category(), "green-tea", units=50)


def add(client, product):
    return client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": 1}, content_type="application/json"
    )


def test_cart_api_writes_are_limited_with_the_api_error_shape(client, tight_limits, product):
    assert add(client, product).status_code in (200, 201)
    item_id = client.get(reverse("api-cart")).json()["items"][0]["id"]
    assert client.patch(
        reverse("api-cart-item-detail", args=[item_id]), {"quantity": 2}, content_type="application/json"
    ).status_code == 200

    blocked = add(client, product)

    assert_blocked(blocked)
    assert blocked.json()["code"] == "throttled"
    assert set(blocked.json()) == {"code", "message", "details"}


def test_reading_the_cart_is_not_limited(client, tight_limits, product):
    for _ in range(5):
        assert client.get(reverse("api-cart")).status_code == 200
    for _ in range(5):
        assert client.get(reverse("api-cart-items")).status_code != 429


def test_a_blocked_cart_write_changes_nothing(client, tight_limits, product):
    add(client, product)
    add(client, product)
    stock_before = product.__class__.objects.get(pk=product.pk).stock
    assert_blocked(add(client, product))
    assert product.__class__.objects.get(pk=product.pk).stock == stock_before
