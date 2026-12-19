"""Security headers on the storefront, dashboard, admin, API and PayHere pages."""

import re

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.tests.helpers import make_category, make_product
from apps.core.security import build_policy
from apps.payments.tests.test_pages import guest_checkout


def csp(response):
    return response["Content-Security-Policy"]


def directive(response, name):
    for part in csp(response).split(";"):
        part = part.strip()
        if part.split(" ")[0] == name:
            return part.split(" ")[1:]
    return None


def assert_secure_headers(response):
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert response["X-Frame-Options"] == "DENY"
    assert directive(response, "frame-ancestors") == ["'none'"]
    assert directive(response, "object-src") == ["'none'"]
    assert "'unsafe-inline'" not in directive(response, "script-src")
    assert "'unsafe-eval'" not in csp(response)


@pytest.fixture
def product(db):
    return make_product(make_category(), "green-tea", units=10)


@pytest.mark.django_db
@pytest.mark.parametrize("name", ["home", "product_list", "cart_page", "login", "register", "privacy_policy"])
def test_storefront_pages_load_with_security_headers(client, product, name):
    response = client.get(reverse(name))
    assert response.status_code == 200
    assert_secure_headers(response)


def test_product_page_loads_with_security_headers(client, product):
    response = client.get(reverse("product_detail", args=[product.slug]))
    assert response.status_code == 200
    assert_secure_headers(response)


def test_inline_scripts_carry_this_responses_nonce(client, product):
    client.post(reverse("api-cart-items"), {"product_id": product.id, "quantity": 1}, content_type="application/json")
    for name in ("cart_page", "checkout"):
        response = client.get(reverse(name))
        nonce = re.search(r"'nonce-([^']+)'", csp(response)).group(1)
        inline_scripts = re.findall(r"<script(?![^>]*\bsrc=)(?![^>]*application/json)([^>]*)>", response.content.decode())
        assert inline_scripts, name
        assert all(f'nonce="{nonce}"' in attrs for attrs in inline_scripts), name


def test_each_response_gets_a_new_nonce(client, db):
    first = directive(client.get(reverse("home")), "script-src")
    second = directive(client.get(reverse("home")), "script-src")
    assert first != second


@pytest.mark.django_db
def test_dashboard_and_admin_load_with_security_headers(client):
    manager = User.objects.create_user(email="m@example.com", password="a-strong-pass-123", is_staff=True)
    manager.groups.add(Group.objects.get(name="Shop Manager"))
    client.force_login(manager)
    for url in (reverse("dashboard_home"), reverse("admin:index")):
        response = client.get(url)
        assert response.status_code == 200, url
        assert_secure_headers(response)


def test_api_responses_carry_security_headers(client, product):
    response = client.get("/api/v1/products/")
    assert response.status_code == 200
    assert_secure_headers(response)


def test_pay_page_may_post_its_form_to_payhere(product):
    client, response = guest_checkout(product)
    pay = client.get(response.url)
    assert pay.status_code == 200
    assert {"'self'", "https://sandbox.payhere.lk", "https://www.payhere.lk"} <= set(directive(pay, "form-action"))


def test_payhere_return_and_cancel_pages_still_work(product):
    client, response = guest_checkout(product)
    order_number = response.url.split("/")[-3]
    for name in ("payhere_return", "payhere_cancel"):
        page = client.get(reverse(name, args=[order_number]), follow=True)
        assert page.status_code == 200, name
        assert_secure_headers(page)


@pytest.mark.django_db
def test_swagger_ui_allows_its_cdn_only_on_that_page(client):
    docs = client.get(reverse("api-docs"))
    assert docs.status_code == 200
    assert "https://cdn.jsdelivr.net" in directive(docs, "script-src")
    assert "<script>" not in docs.content.decode()  # start-up script is served separately, not inline
    assert "https://cdn.jsdelivr.net" not in csp(client.get(reverse("home")))


@pytest.mark.django_db
def test_report_only_mode_uses_the_report_only_header(client, settings):
    settings.CSP_REPORT_ONLY = True
    response = client.get(reverse("home"))
    assert "Content-Security-Policy" not in response
    assert "frame-ancestors 'none'" in response["Content-Security-Policy-Report-Only"]


def test_build_policy_merges_extra_sources_and_nonce():
    policy = build_policy({"script-src": ["'self'"]}, nonce="abc", extra={"script-src": ["https://x.test"], "img-src": ["data:"]})
    assert policy == "script-src 'self' https://x.test 'nonce-abc'; img-src data:"
