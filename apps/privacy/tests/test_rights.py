"""Download my data, delete my account, and the guest-data retention command."""

import json
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.urls import reverse

from apps.accounts.models import User
from apps.core.models import AuditLog, SiteSettings
from apps.orders.models import Address, Order
from apps.privacy import consent
from apps.privacy.models import ConsentRecord
from apps.privacy.tests.helpers import make_order

PASSWORD = "a-strong-pass-123"


@pytest.fixture
def customer(db):
    return User.objects.create_user(email="customer@example.com", password=PASSWORD, full_name="Nimal Perera")


@pytest.fixture
def signed_in(client, customer):
    client.force_login(customer)
    return client


def make_address(user, **extra):
    return Address.objects.create(
        user=user, full_name="Nimal Perera", phone="0771234567", line1="12 Main Street", city="Kandy",
        district="Kandy", **extra,
    )


# ---- download my data ----

@pytest.mark.django_db
def test_download_requires_sign_in(client):
    response = client.get(reverse("download_my_data"))
    assert response.status_code == 302
    assert reverse("login") in response.url


def test_download_contains_only_the_customers_own_data(signed_in, customer):
    own = make_order(user=customer)
    make_address(customer)
    consent.record_consent(purpose=consent.Purpose.PRIVACY_POLICY, granted=True, source=consent.Source.REGISTRATION, user=customer)

    other = User.objects.create_user(email="other@example.com", password=PASSWORD)
    other_order = make_order(user=other)
    make_address(other, line2="Other person's flat")
    guest_order = make_order(guest_email="customer@example.com")  # same email, but not linked to the account
    consent.record_consent(purpose=consent.Purpose.PRIVACY_POLICY, granted=True, source=consent.Source.REGISTRATION, user=other)

    response = signed_in.get(reverse("download_my_data"))

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert "attachment" in response["Content-Disposition"]
    data = json.loads(response.content)
    assert data["account"]["email"] == "customer@example.com"
    assert [o["order_number"] for o in data["orders"]] == [own.order_number]
    assert data["orders"][0]["total"] == "550.00"  # money as a string, never a float
    assert data["orders"][0]["items"] == [{"product_name": "Green Tea", "unit_price": "100.00", "quantity": 2}]
    assert len(data["addresses"]) == 1 and len(data["consents"]) == 1
    body = response.content.decode()
    assert other_order.order_number not in body
    assert guest_order.order_number not in body
    assert "other@example.com" not in body and "Other person's flat" not in body


# ---- delete my account ----

def test_wrong_password_changes_nothing(signed_in, customer):
    response = signed_in.post(reverse("delete_my_account"), {"password": "wrong-password"})
    assert response.status_code == 200
    customer.refresh_from_db()
    assert customer.email == "customer@example.com" and customer.is_active


def test_delete_anonymises_the_account_and_keeps_order_totals(signed_in, customer):
    order = make_order(user=customer)
    make_address(customer)
    consent.record_consent(purpose=consent.Purpose.PRIVACY_POLICY, granted=True, source=consent.Source.REGISTRATION, user=customer)

    response = signed_in.post(reverse("delete_my_account"), {"password": PASSWORD})

    assert response.status_code == 302
    customer.refresh_from_db()
    assert customer.email == f"deleted-user-{customer.pk}@anonymised.invalid"
    assert customer.full_name == "" and not customer.is_active and not customer.has_usable_password()

    order.refresh_from_db()
    assert order.user == customer
    assert (order.subtotal, order.delivery_fee, order.total) == (Decimal("200.00"), Decimal("350.00"), Decimal("550.00"))
    assert order.items.get().product_name == "Green Tea"
    assert order.shipping_full_name == "Removed" and order.shipping_phone == "" and order.shipping_line1 == "Removed"
    assert order.shipping_district == "Kandy"
    assert not Address.objects.exists()
    assert ConsentRecord.objects.filter(user=customer).count() == 1  # the consent history is kept

    entry = AuditLog.objects.get(action="privacy.account_anonymised")
    assert "customer@example.com" not in json.dumps([entry.actor, entry.details])

    # Signed out, and cannot sign in again.
    assert "_auth_user_id" not in signed_in.session
    assert not signed_in.login(email="customer@example.com", password=PASSWORD)


def test_delete_is_refused_while_an_order_is_active(signed_in, customer):
    order = make_order(user=customer, status=Order.Status.SHIPPED)
    response = signed_in.post(reverse("delete_my_account"), {"password": PASSWORD}, follow=True)
    assert "still being processed or delivered" in response.content.decode()
    customer.refresh_from_db()
    order.refresh_from_db()
    assert customer.is_active and order.shipping_full_name == "Nimal Perera"


def test_delete_is_refused_for_staff_accounts(client, customer):
    customer.groups.add(Group.objects.get(name="Staff"))
    client.force_login(customer)
    client.post(reverse("delete_my_account"), {"password": PASSWORD})
    customer.refresh_from_db()
    assert customer.is_active


# ---- guest-data retention command ----

def run_retention(*args):
    from io import StringIO

    out = StringIO()
    call_command("anonymise_guest_data", *args, stdout=out)
    return out.getvalue()


@pytest.mark.django_db
def test_retention_does_nothing_while_unset():
    order = make_order(guest_email="guest@example.com", days_ago=4000)
    assert SiteSettings.load().guest_data_retention_days is None
    assert "not set" in run_retention()
    order.refresh_from_db()
    assert order.guest_email == "guest@example.com"


@pytest.mark.django_db
def test_retention_anonymises_only_old_finished_guest_data(customer):
    settings_row = SiteSettings.load()
    settings_row.guest_data_retention_days = 30
    settings_row.save()

    old = make_order(guest_email="old@example.com", days_ago=31)
    old_cancelled = make_order(guest_email="c@example.com", days_ago=31, status=Order.Status.CANCELLED)
    recent = make_order(guest_email="recent@example.com", days_ago=5)
    old_active = make_order(guest_email="active@example.com", days_ago=31, status=Order.Status.PROCESSING)
    old_customer = make_order(user=customer, days_ago=31)
    guest_consent = consent.record_consent(
        purpose=consent.Purpose.PRIVACY_POLICY, granted=True, source=consent.Source.CHECKOUT, guest_email="old@example.com"
    )
    ConsentRecord.objects.filter(pk=guest_consent.pk).update(created_at=old.placed_at)

    assert "Would anonymise 2 guest order(s) and 1" in run_retention("--dry-run")
    old.refresh_from_db()
    assert old.guest_email == "old@example.com"

    assert "Anonymised 2 guest order(s) and 1" in run_retention()

    for order in (old, old_cancelled):
        order.refresh_from_db()
        assert order.guest_email == f"guest-order-{order.pk}@anonymised.invalid"
        assert order.shipping_full_name == "Removed" and order.shipping_phone == ""
        assert order.total == Decimal("550.00")
    for order in (recent, old_active, old_customer):
        order.refresh_from_db()
        assert order.shipping_full_name == "Nimal Perera"
    guest_consent.refresh_from_db()
    assert guest_consent.guest_email == "" and guest_consent.granted

    assert "Anonymised 0 guest order(s) and 0" in run_retention()  # idempotent
