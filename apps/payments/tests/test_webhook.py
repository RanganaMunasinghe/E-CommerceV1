"""The PayHere notify webhook: receipt, verification and processing
(see docs/ARCHITECTURE.md, "PayHere"). Signed fake notifications only."""

from datetime import timedelta

import pytest
from django.core import mail
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Product
from apps.orders import services as order_services
from apps.orders.models import Order
from apps.payments import services
from apps.payments.models import Payment, PaymentNotification
from apps.payments.tests.helpers import (
    make_overdue,
    make_payhere_order,
    notification_data,
    receive_and_process,
)

NOTIFY = "payhere_notify"


def post_notification(data):
    # enforce_csrf_checks: PayHere sends no CSRF token, so the view must not need one.
    return Client(enforce_csrf_checks=True).post(reverse(NOTIFY), data)


@pytest.fixture
def order_and_product(db):
    return make_payhere_order()


@pytest.mark.django_db
def test_valid_success_marks_the_order_paid_once_and_emails_the_customer(
    order_and_product, django_capture_on_commit_callbacks
):
    order, product = order_and_product
    with django_capture_on_commit_callbacks(execute=True):
        response = post_notification(notification_data(order))
    assert response.status_code == 200
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID
    assert order.stock_status == Order.StockStatus.COMMITTED
    assert order.status == Order.Status.PENDING  # stays PENDING until staff process it
    assert Product.objects.get(pk=product.pk).stock == 8  # confirming never touches stock
    payment = Payment.objects.get()
    assert payment.status == Payment.Status.SUCCESS and payment.confirmed_order
    assert payment.review_status == Payment.ReviewStatus.NOT_REQUIRED
    notification = PaymentNotification.objects.get()
    assert notification.outcome == PaymentNotification.Outcome.CONFIRMED and notification.processed_at
    assert len(mail.outbox) == 1 and order.order_number in mail.outbox[0].subject


@pytest.mark.django_db
def test_placing_a_payhere_order_sends_no_confirmation_email_yet(django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        make_payhere_order()
    assert len(mail.outbox) == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    "change",
    [
        {"md5sig": "0" * 32},
        {"merchant_id": "999999"},
        {"payhere_amount": "1.00"},  # changed after signing: signature no longer matches
    ],
)
def test_forged_or_tampered_notifications_are_rejected_and_nothing_is_stored(order_and_product, change):
    order, _ = order_and_product
    data = notification_data(order)
    data.update(change)
    response = post_notification(data)
    assert response.status_code == 400
    assert not PaymentNotification.objects.exists() and not Payment.objects.exists()
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.UNPAID


@pytest.mark.django_db
def test_correctly_signed_but_wrong_merchant_is_rejected(order_and_product):
    order, _ = order_and_product
    response = post_notification(notification_data(order, merchant_id="999999"))
    assert response.status_code == 400
    assert not PaymentNotification.objects.exists()


@pytest.mark.django_db
def test_unknown_order_and_cod_orders_are_rejected(order_and_product):
    order, _ = order_and_product
    Order.objects.filter(pk=order.pk).update(payment_method=Order.PaymentMethod.COD)
    assert post_notification(notification_data(order)).status_code == 400
    order.order_number = "ORD-DOES-NOT-EXIST"
    assert post_notification(notification_data(order)).status_code == 400
    assert not PaymentNotification.objects.exists()


@pytest.mark.django_db
def test_missing_fields_and_unknown_status_codes_are_rejected(order_and_product):
    order, _ = order_and_product
    data = notification_data(order)
    del data["payment_id"]
    assert post_notification(data).status_code == 400
    assert post_notification(notification_data(order, status_code=7)).status_code == 400
    assert not PaymentNotification.objects.exists()


@pytest.mark.django_db
def test_get_is_not_allowed(client):
    assert client.get(reverse(NOTIFY)).status_code == 405


@pytest.mark.django_db
@pytest.mark.parametrize("status_code, status", [(0, "PENDING"), (-1, "CANCELLED"), (-2, "FAILED")])
def test_non_success_statuses_are_recorded_only(order_and_product, status_code, status):
    order, product = order_and_product
    assert post_notification(notification_data(order, status_code=status_code)).status_code == 200
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING
    assert order.payment_status == Order.PaymentStatus.UNPAID
    assert order.stock_status == Order.StockStatus.HELD  # the customer can still retry
    assert Payment.objects.get().status == status
    assert Payment.objects.get().review_status == Payment.ReviewStatus.NOT_REQUIRED
    assert PaymentNotification.objects.get().outcome == PaymentNotification.Outcome.RECORDED
    assert Product.objects.get(pk=product.pk).stock == 8


@pytest.mark.django_db
@pytest.mark.parametrize("kwargs", [{"amount": "600.00"}, {"currency": "USD"}])
def test_wrong_amount_or_currency_is_flagged_and_never_confirms(order_and_product, kwargs):
    order, _ = order_and_product
    assert post_notification(notification_data(order, **kwargs)).status_code == 200
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.UNPAID
    payment = Payment.objects.get()
    assert payment.review_status == Payment.ReviewStatus.FLAGGED
    assert payment.review_reason == Payment.ReviewReason.MISMATCH


@pytest.mark.django_db
def test_a_repeated_notification_is_stored_once_and_keeps_the_first_receipt_time(
    order_and_product, django_capture_on_commit_callbacks
):
    order, _ = order_and_product
    first = timezone.now() - timedelta(minutes=5)
    data = notification_data(order)
    with django_capture_on_commit_callbacks(execute=True):
        services.process_notification(services.receive_notification(data, received_at=first).pk)
        services.process_notification(services.receive_notification(data, received_at=timezone.now()).pk)
        assert post_notification(data).status_code == 200
    notification = PaymentNotification.objects.get()
    assert notification.delivery_count == 3
    assert notification.received_at == first
    assert Payment.objects.count() == 1
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_a_second_successful_payment_for_a_paid_order_is_flagged(order_and_product):
    order, _ = order_and_product
    receive_and_process(order, payment_id="PAY-1")
    receive_and_process(order, payment_id="PAY-2")
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID
    second = Payment.objects.get(payment_id="PAY-2")
    assert not second.confirmed_order
    assert second.review_status == Payment.ReviewStatus.FLAGGED
    assert second.review_reason == Payment.ReviewReason.DUPLICATE


@pytest.mark.django_db
def test_received_after_the_deadline_is_flagged_and_confirms_nothing(order_and_product):
    order, product = order_and_product
    received = order.payment_due_at + timedelta(seconds=1)
    receive_and_process(order, received_at=received)
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.UNPAID
    assert order.stock_status == Order.StockStatus.HELD
    payment = Payment.objects.get()
    assert payment.review_reason == Payment.ReviewReason.LATE
    assert payment.review_status == Payment.ReviewStatus.FLAGGED


@pytest.mark.django_db
def test_received_before_the_deadline_but_processed_after_it_still_confirms(order_and_product):
    """The deadline is judged by received_at, never by when processing runs."""
    order, _ = order_and_product
    order = make_overdue(order)  # the deadline passed two minutes ago...
    received = order.payment_due_at - timedelta(seconds=1)  # ...but PayHere's notice arrived just before it
    notification = services.receive_notification(notification_data(order), received_at=received)
    services.process_notification(notification.pk)
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID
    assert order.stock_status == Order.StockStatus.COMMITTED


@pytest.mark.django_db
def test_a_processing_crash_still_answers_200_and_leaves_the_notification_for_later(order_and_product, monkeypatch):
    order, _ = order_and_product

    def crash(notification_id):
        raise RuntimeError("database hiccup")

    monkeypatch.setattr(services, "process_notification", crash)
    assert post_notification(notification_data(order)).status_code == 200
    notification = PaymentNotification.objects.get()
    assert notification.processed_at is None
    assert notification.processing_error == "RuntimeError"
    monkeypatch.undo()
    services.process_pending_notifications()
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID


@pytest.mark.django_db
def test_chargeback_sets_charged_back_flags_and_changes_nothing_else(order_and_product):
    order, product = order_and_product
    receive_and_process(order)
    receive_and_process(order, status_code=-3)
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.CHARGED_BACK
    assert order.status == Order.Status.PENDING
    assert order.stock_status == Order.StockStatus.COMMITTED
    assert Product.objects.get(pk=product.pk).stock == 8
    payment = Payment.objects.get()
    assert payment.status == Payment.Status.CHARGEBACK
    assert payment.review_reason == Payment.ReviewReason.CHARGEBACK
    assert payment.review_status == Payment.ReviewStatus.FLAGGED


@pytest.mark.django_db
def test_a_chargeback_is_never_treated_as_a_new_payment(order_and_product):
    order, _ = order_and_product
    receive_and_process(order, status_code=-3)
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.UNPAID
    assert order.stock_status == Order.StockStatus.HELD


@pytest.mark.django_db
def test_a_late_pending_status_never_downgrades_a_successful_payment(order_and_product):
    order, _ = order_and_product
    receive_and_process(order)
    receive_and_process(order, status_code=0)
    assert Payment.objects.get().status == Payment.Status.SUCCESS


@pytest.mark.django_db
def test_success_for_an_order_the_customer_cancelled_is_flagged(order_and_product):
    order, product = order_and_product
    order_services.cancel_order(order, by=Order.CancelReason.CUSTOMER)
    receive_and_process(order)
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED
    assert order.payment_status == Order.PaymentStatus.UNPAID
    assert Product.objects.get(pk=product.pk).stock == 10
    assert Payment.objects.get().review_reason == Payment.ReviewReason.ORDER_CANCELLED
