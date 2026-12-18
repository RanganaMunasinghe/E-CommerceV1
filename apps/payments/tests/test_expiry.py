"""expire_unpaid_orders and the Retrieval API lookup (see
docs/ARCHITECTURE.md, "Expiry"). Nothing here calls PayHere: lookups use a
fake client, or urlopen is replaced."""

import io
import json
import urllib.error
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.catalog.models import Product
from apps.orders.models import Order
from apps.payments import retrieval, services
from apps.payments.models import Payment, PaymentLookup, PaymentNotification
from apps.payments.tests.helpers import make_overdue, make_payhere_order, notification_data, receive_and_process


class FakeClient:
    def __init__(self, payments=None, error=None):
        self.payments = payments or []
        self.error = error
        self.calls = []

    def search(self, order_id):
        self.calls.append(order_id)
        if self.error:
            raise self.error
        return self.payments


@pytest.mark.django_db
def test_an_order_is_not_expired_before_its_deadline_plus_the_safety_margin():
    order, product = make_payhere_order()
    order = make_overdue(order, seconds_past=59)
    assert services.expire_unpaid_orders(lookup=False)["expired"] == 0
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING
    assert Product.objects.get(pk=product.pk).stock == 8


@pytest.mark.django_db
def test_expiry_cancels_and_releases_stock_exactly_once():
    order, product = make_payhere_order()
    make_overdue(order)
    assert services.expire_unpaid_orders(lookup=False)["expired"] == 1
    assert services.expire_unpaid_orders(lookup=False)["expired"] == 0  # idempotent
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED
    assert order.cancel_reason == Order.CancelReason.PAYMENT_EXPIRED
    assert order.stock_status == Order.StockStatus.RELEASED
    assert order.payment_status == Order.PaymentStatus.UNPAID
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_the_deadline_is_never_refreshed():
    order, _ = make_payhere_order()
    assert order.payment_due_at == order.placed_at + timedelta(minutes=30)
    receive_and_process(order, status_code=-2)  # a failed attempt
    receive_and_process(order, status_code=0, payment_id="PAY-RETRY")
    due = order.payment_due_at
    order.refresh_from_db()
    assert order.payment_due_at == due


@pytest.mark.django_db
def test_paid_orders_are_never_expired():
    order, _ = make_payhere_order()
    receive_and_process(order)
    make_overdue(order)
    assert services.expire_unpaid_orders(lookup=False)["expired"] == 0
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING and order.payment_status == Order.PaymentStatus.PAID


@pytest.mark.django_db
def test_an_in_time_success_waiting_unprocessed_is_processed_first_and_the_order_is_kept():
    order, product = make_payhere_order()
    order = make_overdue(order)
    services.receive_notification(
        notification_data(order), received_at=order.payment_due_at - timedelta(seconds=5)
    )  # stored, never processed (as if processing had crashed)
    summary = services.expire_unpaid_orders(lookup=False)
    assert summary["expired"] == 0
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID
    assert order.stock_status == Order.StockStatus.COMMITTED
    assert Product.objects.get(pk=product.pk).stock == 8


@pytest.mark.django_db
def test_an_in_time_notification_that_cannot_be_processed_keeps_the_stock_held(monkeypatch):
    order, product = make_payhere_order()
    order = make_overdue(order)
    services.receive_notification(notification_data(order), received_at=order.payment_due_at - timedelta(seconds=5))

    def crash(notification_id):
        raise RuntimeError("boom")

    monkeypatch.setattr(services, "process_notification", crash)
    summary = services.expire_unpaid_orders(lookup=False)
    assert summary["errors"] == 1 and summary["expired"] == 0
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING and order.stock_status == Order.StockStatus.HELD
    assert Product.objects.get(pk=product.pk).stock == 8


@pytest.mark.django_db
def test_a_success_arriving_after_expiry_is_flagged_late_and_restores_nothing():
    order, product = make_payhere_order()
    make_overdue(order)
    services.expire_unpaid_orders(lookup=False)
    receive_and_process(order)
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED
    assert order.payment_status == Order.PaymentStatus.UNPAID
    assert Product.objects.get(pk=product.pk).stock == 10
    payment = Payment.objects.get()
    assert payment.review_reason == Payment.ReviewReason.LATE
    assert payment.review_status == Payment.ReviewStatus.FLAGGED


@pytest.mark.django_db
def test_an_in_time_success_meeting_an_already_expired_order_is_flagged_as_received_in_time():
    order, _ = make_payhere_order()
    order = make_overdue(order)
    services.expire_unpaid_orders(lookup=False)
    receive_and_process(order, received_at=order.payment_due_at - timedelta(seconds=1))
    assert Payment.objects.get().review_reason == Payment.ReviewReason.RECEIVED_IN_TIME


# ---- Retrieval API lookup ----


@pytest.mark.django_db
def test_lookup_is_skipped_when_the_retrieval_api_is_not_configured():
    order, _ = make_payhere_order()
    make_overdue(order)
    summary = services.expire_unpaid_orders()
    assert summary["expired"] == 1
    assert summary["lookups"]["skipped"] == 1
    assert PaymentLookup.objects.get(order=order).outcome == PaymentLookup.Outcome.SKIPPED


@pytest.mark.django_db
def test_a_payment_found_by_lookup_is_recorded_and_flagged_but_restores_nothing():
    order, product = make_payhere_order()
    make_overdue(order)
    services.expire_unpaid_orders(lookup=False)
    client = FakeClient(payments=[
        {"payment_id": "320000999", "order_id": order.order_number, "status": "RECEIVED",
         "currency": "LKR", "amount": 650.0, "payment_method": {"method": "VISA"}},
        {"payment_id": "320000998", "order_id": order.order_number, "status": "REFUNDED",
         "currency": "LKR", "amount": 650.0},
    ])
    counts = services.lookup_expired_orders(client=client)
    assert counts["found"] == 1
    payment = Payment.objects.get()
    assert payment.payment_id == "320000999"
    assert payment.source == Payment.Source.RETRIEVAL
    assert payment.review_reason == Payment.ReviewReason.FOUND_BY_LOOKUP
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_a_failed_lookup_never_delays_the_release_and_is_not_retried():
    order, product = make_payhere_order()
    make_overdue(order)
    services.expire_unpaid_orders(lookup=False)
    client = FakeClient(error=retrieval.RetrievalError("HTTP 500"))
    assert services.lookup_expired_orders(client=client)["failed"] == 1
    assert services.lookup_expired_orders(client=client) == {"looked_up": 0, "found": 0, "failed": 0, "skipped": 0}
    assert client.calls == [order.order_number]  # once only
    assert PaymentLookup.objects.get(order=order).outcome == PaymentLookup.Outcome.FAILED
    order.refresh_from_db()
    assert order.stock_status == Order.StockStatus.RELEASED
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_management_command_runs(capsys):
    order, _ = make_payhere_order()
    make_overdue(order)
    out = io.StringIO()
    call_command("expire_unpaid_orders", "--no-lookup", stdout=out)
    assert "Expired 1 order(s)" in out.getvalue()


# ---- Retrieval client, with urlopen replaced ----


class FakeResponse:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_urlopen(responses, seen):
    def opener(request, timeout):
        seen.append((request.get_method(), request.full_url, dict(request.header_items()), timeout))
        result = responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return FakeResponse(result)
    return opener


@pytest.fixture
def configured(settings, monkeypatch):
    settings.PAYHERE_APP_ID = "fake-app-id"
    settings.PAYHERE_APP_SECRET = "fake-app-secret"
    monkeypatch.setattr(retrieval, "MIN_SECONDS_BETWEEN_REQUESTS", 0)


def test_client_gets_a_token_then_searches_by_order_id(configured, monkeypatch):
    seen = []
    monkeypatch.setattr(retrieval.urllib.request, "urlopen", fake_urlopen([
        {"access_token": "tok", "token_type": "bearer", "expires_in": 599, "scope": "SANDBOX"},
        {"status": 1, "msg": "Payments with order id found", "data": [{"payment_id": "1", "status": "RECEIVED"}]},
    ], seen))
    result = retrieval.RetrievalClient().search("ORD-1")
    assert result == [{"payment_id": "1", "status": "RECEIVED"}]
    token_call, search_call = seen
    assert token_call[0] == "POST" and token_call[1] == "https://sandbox.payhere.lk/merchant/v1/oauth/token"
    assert token_call[2]["Authorization"].startswith("Basic ")
    assert search_call[0] == "GET"
    assert search_call[1] == "https://sandbox.payhere.lk/merchant/v1/payment/search?order_id=ORD-1"
    assert search_call[2]["Authorization"] == "Bearer tok"
    assert search_call[3] == retrieval.TIMEOUT_SECONDS


def test_client_no_records_is_an_empty_list(configured, monkeypatch):
    monkeypatch.setattr(retrieval.urllib.request, "urlopen", fake_urlopen([
        {"access_token": "tok"}, {"status": -1, "msg": "No payments found", "data": None},
    ], []))
    assert retrieval.RetrievalClient().search("ORD-1") == []


@pytest.mark.parametrize("failure", [
    {"status": -2, "msg": "Authentication error", "data": None},
    urllib.error.URLError("unreachable"),
    TimeoutError(),
])
def test_client_failures_raise_retrieval_error(configured, monkeypatch, failure):
    monkeypatch.setattr(retrieval.urllib.request, "urlopen", fake_urlopen([{"access_token": "tok"}, failure], []))
    with pytest.raises(retrieval.RetrievalError):
        retrieval.RetrievalClient().search("ORD-1")


def test_client_error_messages_never_contain_the_credentials(configured, monkeypatch):
    error = urllib.error.HTTPError("https://x", 401, "fake-app-secret leaked?", {}, None)
    monkeypatch.setattr(retrieval.urllib.request, "urlopen", fake_urlopen([error], []))
    with pytest.raises(retrieval.RetrievalError) as info:
        retrieval.RetrievalClient().search("ORD-1")
    assert "fake-app" not in str(info.value)


@pytest.mark.django_db
def test_unprocessed_notifications_are_processed_by_the_expiry_run():
    order, _ = make_payhere_order()
    services.receive_notification(notification_data(order), received_at=timezone.now())
    services.expire_unpaid_orders(lookup=False)
    assert PaymentNotification.objects.get().processed_at is not None
