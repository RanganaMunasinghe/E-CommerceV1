import ast
from pathlib import Path

import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.tests.helpers import make_category, make_product
from apps.orders.models import Order
from apps.privacy import consent
from apps.privacy.models import ConsentRecord

NOTE = "Template, not legal advice."


@pytest.mark.django_db
@pytest.mark.parametrize("name", ["privacy_policy", "terms"])
def test_privacy_and_terms_pages_show_the_template_note(client, name):
    response = client.get(reverse(name))
    assert response.status_code == 200
    assert NOTE in response.content.decode()
    assert consent.POLICY_VERSION in response.content.decode()


@pytest.mark.django_db
def test_footer_links_to_privacy_and_terms(client):
    page = client.get(reverse("privacy_policy")).content.decode()
    assert f'href="{reverse("terms")}"' in page


# ---- banner ----

@pytest.mark.django_db
def test_banner_is_shown_until_answered_and_records_the_choice(client):
    assert "consent-banner" in client.get(reverse("terms")).content.decode()

    response = client.post(reverse("banner_consent"), {"choice": "accept", "next": reverse("terms")})

    assert response.status_code == 302
    assert response.url == reverse("terms")
    record = ConsentRecord.objects.get()
    assert record.purpose == ConsentRecord.Purpose.OPTIONAL_COOKIES
    assert record.granted is True
    assert record.policy_version == consent.POLICY_VERSION
    assert record.source == ConsentRecord.Source.BANNER
    assert record.session_key and record.user is None and record.created_at
    assert response.cookies[consent.BANNER_COOKIE].value == f"{consent.POLICY_VERSION}:1"
    assert "consent-banner" not in client.get(reverse("terms")).content.decode()


@pytest.mark.django_db
def test_essential_only_records_a_refusal(client):
    client.post(reverse("banner_consent"), {"choice": "essential"})
    assert ConsentRecord.objects.get().granted is False


@pytest.mark.django_db
def test_banner_links_a_signed_in_user(client):
    user = User.objects.create_user(email="a@example.com", password="a-strong-pass-123")
    client.force_login(user)
    client.post(reverse("banner_consent"), {"choice": "accept"})
    assert ConsentRecord.objects.get().user == user


@pytest.mark.django_db
def test_banner_refuses_an_offsite_next_url(client):
    response = client.post(reverse("banner_consent"), {"choice": "accept", "next": "https://evil.example/"})
    assert response.url == "/"


@pytest.mark.django_db
def test_banner_needs_post(client):
    assert client.get(reverse("banner_consent")).status_code == 405


@pytest.mark.django_db
def test_banner_asks_again_after_a_policy_version_change(client):
    client.cookies[consent.BANNER_COOKIE] = "1999-01-01:1"
    assert "consent-banner" in client.get(reverse("terms")).content.decode()


def test_consent_records_cannot_be_edited(db):
    record = consent.record_consent(
        purpose=consent.Purpose.PRIVACY_POLICY, granted=True, source=consent.Source.CHECKOUT, guest_email="g@example.com"
    )
    record.granted = False
    with pytest.raises(RuntimeError):
        record.save()


# ---- registration and checkout ----

REGISTER = {
    "email": "new@example.com",
    "full_name": "Nimal Perera",
    "password1": "a-strong-pass-123",
    "password2": "a-strong-pass-123",
}


@pytest.mark.django_db
def test_registration_requires_consent(client):
    response = client.post(reverse("register"), REGISTER)
    assert response.status_code == 200
    assert not User.objects.exists()
    assert not ConsentRecord.objects.exists()


@pytest.mark.django_db
def test_registration_records_consent(client):
    client.post(reverse("register"), dict(REGISTER, accept_privacy="on"))
    record = ConsentRecord.objects.get()
    assert record.user == User.objects.get(email="new@example.com")
    assert record.purpose == ConsentRecord.Purpose.PRIVACY_POLICY
    assert record.source == ConsentRecord.Source.REGISTRATION
    assert record.granted and record.policy_version == consent.POLICY_VERSION


CHECKOUT = {
    "full_name": "Nimal Perera",
    "phone": "0771234567",
    "line1": "12 Main Street",
    "city": "Kandy",
    "district": "Kandy",
    "payment_method": "COD",
}


@pytest.fixture
def cart_client(client, db):
    product = make_product(make_category(), "green-tea", units=10)
    client.post(reverse("api-cart-items"), {"product_id": product.id, "quantity": 1}, content_type="application/json")
    return client


def test_guest_checkout_requires_consent(cart_client):
    response = cart_client.post(reverse("checkout"), dict(CHECKOUT, email="guest@example.com"))
    assert response.status_code == 200
    assert not Order.objects.exists()
    assert not ConsentRecord.objects.exists()


def test_guest_checkout_records_consent_with_the_guest_email(cart_client):
    cart_client.post(reverse("checkout"), dict(CHECKOUT, email="guest@example.com", accept_privacy="on"))
    assert Order.objects.count() == 1
    record = ConsentRecord.objects.get()
    assert record.guest_email == "guest@example.com"
    assert record.user is None
    assert record.source == ConsentRecord.Source.CHECKOUT


def test_signed_in_checkout_records_consent_for_the_user(client, db):
    user = User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")
    client.force_login(user)
    product = make_product(make_category(), "green-tea", units=10)
    client.post(reverse("api-cart-items"), {"product_id": product.id, "quantity": 1}, content_type="application/json")
    client.post(reverse("checkout"), dict(CHECKOUT, accept_privacy="on"))
    assert Order.objects.get().user == user
    assert ConsentRecord.objects.get().user == user


# ---- import rule (docs/ARCHITECTURE.md) ----

def test_privacy_consent_imports_only_privacy_models():
    source = Path(consent.__file__).read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    assert {m for m in imported if m.startswith("apps")} == {"apps.privacy.models"}
