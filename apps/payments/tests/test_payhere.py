"""The PayHere hash and md5sig, checked against the formulas on
https://support.payhere.lk/api-&-mobile-sdk/checkout-api, recomputed here
independently of the code under test."""

from decimal import Decimal

import pytest

from apps.payments import payhere
from apps.payments.tests.helpers import make_payhere_order, md5_upper, notification_data
from conftest import FAKE_MERCHANT_ID, FAKE_MERCHANT_SECRET


@pytest.mark.parametrize(
    "amount, expected",
    [(Decimal("1000"), "1000.00"), (Decimal("1234.5"), "1234.50"), (Decimal("1234567.891"), "1234567.89"),
     (Decimal("0.005"), "0.01")],
)
def test_amount_has_two_decimals_and_no_thousands_separator(amount, expected):
    assert payhere.format_amount(amount) == expected


def test_checkout_hash_follows_the_documented_formula():
    expected = md5_upper(f"{FAKE_MERCHANT_ID}ORD-1" + "1234.50" + "LKR" + md5_upper(FAKE_MERCHANT_SECRET))
    assert payhere.checkout_hash("ORD-1", Decimal("1234.5"), "LKR") == expected


@pytest.mark.django_db
def test_signed_notification_is_valid():
    order, _ = make_payhere_order()
    assert payhere.signature_is_valid(notification_data(order))


@pytest.mark.django_db
@pytest.mark.parametrize(
    "field, value",
    [("payhere_amount", "1.00"), ("status_code", "-2"), ("order_id", "ORD-OTHER"), ("payhere_currency", "USD"),
     ("merchant_id", "999"), ("md5sig", "0" * 32)],
)
def test_any_tampered_field_breaks_the_signature(field, value):
    order, _ = make_payhere_order()
    data = notification_data(order)
    data[field] = value
    assert not payhere.signature_is_valid(data)


@pytest.mark.django_db
def test_a_signature_made_with_another_secret_is_rejected():
    order, _ = make_payhere_order()
    assert not payhere.signature_is_valid(notification_data(order, secret="someone-elses-secret"))


@pytest.mark.django_db
def test_lower_case_md5sig_is_accepted():
    order, _ = make_payhere_order()
    data = notification_data(order)
    data["md5sig"] = data["md5sig"].lower()
    assert payhere.signature_is_valid(data)


@pytest.mark.django_db
def test_checkout_fields_have_every_required_field_and_never_the_secret():
    order, _ = make_payhere_order()
    fields = payhere.checkout_fields(
        order, email="guest@example.com", return_url="https://x/r", cancel_url="https://x/c", notify_url="https://x/n"
    )
    required = {"merchant_id", "return_url", "cancel_url", "notify_url", "first_name", "last_name", "email", "phone",
                "address", "city", "country", "order_id", "items", "currency", "amount", "hash"}
    assert required <= set(fields)
    assert all(fields[name] for name in required)
    assert fields["amount"] == "650.00"  # 2 x 100.00 + Kandy delivery 450.00
    assert fields["first_name"] == "Nimal" and fields["last_name"] == "Perera"
    assert fields["hash"] == payhere.checkout_hash(order.order_number, order.total, order.currency)
    assert FAKE_MERCHANT_SECRET not in str(fields.values())


def test_checkout_url_is_sandbox_unless_turned_off(settings):
    assert payhere.checkout_url() == "https://sandbox.payhere.lk/pay/checkout"
    settings.PAYHERE_SANDBOX = False
    assert payhere.checkout_url() == "https://www.payhere.lk/pay/checkout"


def test_payhere_is_offered_only_when_configured_and_the_currency_is_supported(settings):
    assert payhere.is_available("LKR") and payhere.is_available("USD")
    assert not payhere.is_available("EUR")
    settings.PAYHERE_MERCHANT_ID = ""
    assert not payhere.is_available("LKR")
