"""Real races between the webhook, expiry, cancellation and payment review.

SQLite ignores select_for_update(), so these run only on PostgreSQL, in CI
(see docs/ARCHITECTURE.md, "Database limitation"). Each test starts real
threads with their own database connections.
"""

import threading
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.catalog.models import Product
from apps.orders import services as order_services
from apps.orders.models import Order
from apps.orders.tests.test_concurrency import run_in_threads
from apps.payments import services
from apps.payments.models import Payment, PaymentNotification
from apps.payments.tests.helpers import make_overdue, make_payhere_order, notification_data, shop_manager

requires_postgres = pytest.mark.skipif(
    connection.vendor != "postgresql",
    reason="SQLite ignores select_for_update() and cannot prove a real race; run on PostgreSQL (see CI).",
)


def receive_and_process(data, received_at):
    notification = services.receive_notification(data, received_at=received_at)
    services.process_notification(notification.pk)
    return "processed"


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_delayed_processing_of_an_in_time_notification_races_expiry():
    """Received before the deadline, processed only after it, at the same
    moment the expiry runs. Whichever locks the order first, the in-time
    payment wins: the order is paid and its stock is never released."""
    order, product = make_payhere_order("race-delay")
    order = make_overdue(order)
    notification = services.receive_notification(
        notification_data(order), received_at=order.payment_due_at - timedelta(seconds=5)
    )
    barrier = threading.Barrier(2)

    def process():
        barrier.wait(timeout=5)
        services.process_notification(notification.pk)

    def expire():
        barrier.wait(timeout=5)
        return services.expire_order(order.pk, now=timezone.now())

    results, errors = run_in_threads([process, expire])
    assert errors == [None, None]
    assert results[1] is False
    order.refresh_from_db()
    assert order.status == Order.Status.PENDING
    assert order.payment_status == Order.PaymentStatus.PAID
    assert order.stock_status == Order.StockStatus.COMMITTED
    assert Product.objects.get(pk=product.pk).stock == 8


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_expiry_command_races_a_webhook_still_arriving():
    """The notification is still being received while the expiry command
    runs. Either the payment confirms the order, or the order expired first
    and the in-time payment is flagged for the Shop Manager. Never both,
    and stock is released at most once."""
    order, product = make_payhere_order("race-arrival")
    order = make_overdue(order)
    data = notification_data(order)
    barrier = threading.Barrier(2)

    def webhook():
        barrier.wait(timeout=5)
        return receive_and_process(data, order.payment_due_at - timedelta(seconds=1))

    def expiry():
        barrier.wait(timeout=5)
        return services.expire_unpaid_orders(lookup=False)

    results, errors = run_in_threads([webhook, expiry])
    assert errors == [None, None]
    order.refresh_from_db()
    payment = Payment.objects.get()
    if order.payment_status == Order.PaymentStatus.PAID:
        assert order.status == Order.Status.PENDING
        assert order.stock_status == Order.StockStatus.COMMITTED
        assert Product.objects.get(pk=product.pk).stock == 8
    else:
        assert order.status == Order.Status.CANCELLED
        assert order.stock_status == Order.StockStatus.RELEASED
        assert Product.objects.get(pk=product.pk).stock == 10
        assert payment.review_reason == Payment.ReviewReason.RECEIVED_IN_TIME
        assert payment.review_status == Payment.ReviewStatus.FLAGGED


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_a_duplicate_webhook_delivered_twice_at_once_confirms_exactly_once():
    order, product = make_payhere_order("race-duplicate")
    data = notification_data(order)
    barrier = threading.Barrier(2)

    def webhook():
        barrier.wait(timeout=5)
        return receive_and_process(data, timezone.now())

    results, errors = run_in_threads([webhook, webhook])
    assert errors == [None, None]
    notification = PaymentNotification.objects.get()
    assert notification.delivery_count == 2
    assert notification.outcome == PaymentNotification.Outcome.CONFIRMED
    assert Payment.objects.count() == 1
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID
    assert Product.objects.get(pk=product.pk).stock == 8


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_two_different_successful_payments_at_once_confirm_once_and_flag_the_other():
    order, _ = make_payhere_order("race-two-payments")
    barrier = threading.Barrier(2)

    def pay(payment_id):
        def run():
            barrier.wait(timeout=5)
            return receive_and_process(notification_data(order, payment_id=payment_id), timezone.now())
        return run

    results, errors = run_in_threads([pay("PAY-A"), pay("PAY-B")])
    assert errors == [None, None]
    assert Payment.objects.filter(confirmed_order=True).count() == 1
    extra = Payment.objects.get(confirmed_order=False)
    assert extra.review_reason == Payment.ReviewReason.DUPLICATE
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_customer_cancellation_races_payment_confirmation():
    """Both lock the order. Paid then cancelled: stays PAID, payment flagged
    (confirmed decision 1). Cancelled then paid: payment flagged. Stock is
    released exactly once either way."""
    order, product = make_payhere_order("race-cancel-pay")
    data = notification_data(order)
    barrier = threading.Barrier(2)

    def cancel():
        barrier.wait(timeout=5)
        try:
            order_services.cancel_order(order, by=Order.CancelReason.CUSTOMER)
            return "cancelled"
        except order_services.CannotCancel:
            return "refused"

    def webhook():
        barrier.wait(timeout=5)
        return receive_and_process(data, timezone.now())

    results, errors = run_in_threads([cancel, webhook])
    assert errors == [None, None]
    assert results[0] == "cancelled"
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED
    assert order.stock_status == Order.StockStatus.RELEASED
    assert Product.objects.get(pk=product.pk).stock == 10
    payment = Payment.objects.get()
    assert payment.review_status == Payment.ReviewStatus.FLAGGED
    if order.payment_status == Order.PaymentStatus.PAID:
        assert payment.review_reason == Payment.ReviewReason.PAID_ORDER_CANCELLED
    else:
        assert payment.review_reason == Payment.ReviewReason.ORDER_CANCELLED


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_two_expiry_runs_at_once_release_stock_only_once():
    order, product = make_payhere_order("race-two-expiries")
    make_overdue(order)
    barrier = threading.Barrier(2)

    def expiry():
        barrier.wait(timeout=5)
        return services.expire_unpaid_orders(lookup=False)["expired"]

    results, errors = run_in_threads([expiry, expiry])
    assert errors == [None, None]
    assert sorted(results) == [0, 1]
    assert Product.objects.get(pk=product.pk).stock == 10


@requires_postgres
@pytest.mark.django_db(transaction=True)
def test_two_managers_restoring_the_same_order_at_once_reserve_stock_only_once():
    order, product = make_payhere_order("race-restore")
    make_overdue(order)
    services.expire_unpaid_orders(lookup=False)
    receive_and_process(notification_data(order), timezone.now())
    payment = Payment.objects.get()
    manager = shop_manager()
    barrier = threading.Barrier(2)

    def restore():
        barrier.wait(timeout=5)
        try:
            services.restore_order(payment, user=manager, note="verified", payment_verified=True)
            return "restored"
        except services.ReviewError:
            return "refused"

    results, errors = run_in_threads([restore, restore])
    assert errors == [None, None]
    assert sorted(results) == ["refused", "restored"]
    assert Product.objects.get(pk=product.pk).stock == 8
    order.refresh_from_db()
    assert order.payment_status == Order.PaymentStatus.PAID
