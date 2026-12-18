"""Payment review: Staff view only; Shop Manager restores or decides; every
decision audited; nothing happens on its own (see docs/ARCHITECTURE.md,
"Payment review", and ROADMAP.md confirmed decisions 1 and 2)."""

import pytest
from django.core.exceptions import PermissionDenied
from django.test import Client
from django.urls import reverse

from apps.catalog import stock
from apps.catalog.models import Product
from apps.core.models import AuditLog
from apps.orders import services as order_services
from apps.orders.models import Order
from apps.payments import services
from apps.payments.models import Payment
from apps.payments.tests.helpers import make_overdue, make_payhere_order, receive_and_process, shop_manager, staff_member


def logged_in(user):
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def late_payment(db):
    """A PayHere order that expired, then a successful payment arrived late."""
    order, product = make_payhere_order()
    make_overdue(order)
    services.expire_unpaid_orders(lookup=False)
    receive_and_process(order)
    return Payment.objects.get(), product


# ---- who may do what ----


@pytest.mark.django_db
def test_staff_and_manager_can_view_flagged_payments(late_payment):
    payment, _ = late_payment
    for user in (staff_member(), shop_manager()):
        client = logged_in(user)
        assert client.get(reverse("dashboard_payment_list")).status_code == 200
        response = client.get(reverse("dashboard_payment_detail", args=[payment.pk]))
        assert response.status_code == 200
        assert payment.payment_id in response.content.decode()


@pytest.mark.django_db
def test_customers_and_anonymous_users_cannot_view_payment_review(late_payment, django_user_model):
    payment, _ = late_payment
    customer = django_user_model.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")
    assert logged_in(customer).get(reverse("dashboard_payment_list")).status_code == 403
    assert Client().get(reverse("dashboard_payment_list")).status_code == 302


@pytest.mark.django_db
def test_staff_cannot_restore_or_decide_through_the_dashboard(late_payment):
    payment, product = late_payment
    client = logged_in(staff_member())
    restore = client.post(
        reverse("dashboard_payment_restore", args=[payment.pk]), {"note": "x", "payment_verified": "on"}
    )
    decide = client.post(reverse("dashboard_payment_decide", args=[payment.pk]), {"decision": "NO_ACTION", "note": "x"})
    assert restore.status_code == 403 and decide.status_code == 403
    payment.refresh_from_db()
    assert payment.review_status == Payment.ReviewStatus.FLAGGED
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_staff_cannot_restore_or_decide_even_by_calling_the_service(late_payment):
    payment, _ = late_payment
    staff = staff_member()
    with pytest.raises(PermissionDenied):
        services.restore_order(payment, user=staff, note="x", payment_verified=True)
    with pytest.raises(PermissionDenied):
        services.record_decision(payment, user=staff, decision=Payment.Decision.NO_ACTION, note="x")
    assert not AuditLog.objects.exists()


# ---- restore ----


@pytest.mark.django_db
def test_shop_manager_restores_an_expired_order_and_it_is_audited(late_payment, django_capture_on_commit_callbacks):
    payment, product = late_payment
    manager = shop_manager()
    response = logged_in(manager).post(
        reverse("dashboard_payment_restore", args=[payment.pk]),
        {"note": "Verified in PayHere portal", "payment_verified": "on"},
    )
    assert response.status_code == 302
    order = Order.objects.get()
    assert order.status == Order.Status.PENDING
    assert order.payment_status == Order.PaymentStatus.PAID
    assert order.stock_status == Order.StockStatus.COMMITTED
    assert order.cancel_reason == ""
    assert Product.objects.get(pk=product.pk).stock == 8  # reserved again
    payment.refresh_from_db()
    assert payment.review_status == Payment.ReviewStatus.RESOLVED
    assert payment.decision == Payment.Decision.RESTORED
    assert payment.decided_by == manager and payment.confirmed_order
    entry = AuditLog.objects.get(action="payment.order_restored")
    assert entry.actor == manager.email and entry.target_id == order.order_number


@pytest.mark.django_db
def test_restore_fails_cleanly_when_any_item_is_unavailable(late_payment):
    payment, product = late_payment
    stock.adjust(product, -9, note="sold elsewhere")  # 1 left, the order needs 2
    with pytest.raises(services.RestoreUnavailable):
        services.restore_order(payment, user=shop_manager(), note="try", payment_verified=True)
    order = Order.objects.get()
    assert order.status == Order.Status.CANCELLED
    assert order.stock_status == Order.StockStatus.RELEASED
    assert Product.objects.get(pk=product.pk).stock == 1  # nothing reserved
    payment.refresh_from_db()
    assert payment.review_status == Payment.ReviewStatus.FLAGGED
    assert AuditLog.objects.filter(action="payment.restore_failed").count() == 1


@pytest.mark.django_db
def test_restore_needs_the_payment_verified_and_a_note(late_payment):
    payment, _ = late_payment
    manager = shop_manager()
    with pytest.raises(services.ReviewError):
        services.restore_order(payment, user=manager, note="x", payment_verified=False)
    with pytest.raises(services.ReviewError):
        services.restore_order(payment, user=manager, note="  ", payment_verified=True)
    assert Order.objects.get().status == Order.Status.CANCELLED


@pytest.mark.django_db
def test_only_orders_cancelled_by_payment_expiry_can_be_restored():
    order, _ = make_payhere_order()
    order_services.cancel_order(order, by=Order.CancelReason.CUSTOMER)
    receive_and_process(order)
    payment = Payment.objects.get()
    with pytest.raises(services.ReviewError):
        services.restore_order(payment, user=shop_manager(), note="x", payment_verified=True)


# ---- decisions ----


@pytest.mark.django_db
def test_shop_manager_records_a_refund_decision_and_it_is_audited(late_payment):
    payment, product = late_payment
    manager = shop_manager()
    logged_in(manager).post(
        reverse("dashboard_payment_decide", args=[payment.pk]),
        {"decision": "REFUND_TO_ARRANGE", "note": "Refund via PayHere portal"},
    )
    payment.refresh_from_db()
    assert payment.review_status == Payment.ReviewStatus.RESOLVED
    assert payment.decision == Payment.Decision.REFUND_TO_ARRANGE
    entry = AuditLog.objects.get(action="payment.review_decision")
    assert entry.details["decision"] == "REFUND_TO_ARRANGE" and entry.details["note"] == "Refund via PayHere portal"
    # Recording a decision moves no money and changes neither order nor stock.
    assert Order.objects.get().status == Order.Status.CANCELLED
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_a_decision_needs_a_note_and_a_valid_choice_and_cannot_be_made_twice(late_payment):
    payment, _ = late_payment
    manager = shop_manager()
    with pytest.raises(services.ReviewError):
        services.record_decision(payment, user=manager, decision=Payment.Decision.NO_ACTION, note="")
    with pytest.raises(services.ReviewError):
        services.record_decision(payment, user=manager, decision=Payment.Decision.RESTORED, note="x")
    services.record_decision(payment, user=manager, decision=Payment.Decision.NO_ACTION, note="checked")
    with pytest.raises(services.ReviewError):
        services.record_decision(payment, user=manager, decision=Payment.Decision.NO_ACTION, note="again")


# ---- confirmed decision 1: cancelling a paid order ----


@pytest.mark.django_db
def test_cancelling_a_paid_order_keeps_paid_releases_stock_and_flags_the_payment():
    order, product = make_payhere_order()
    receive_and_process(order)
    order_services.update_order_status(order, Order.Status.CANCELLED, by=Order.CancelReason.STAFF)
    order.refresh_from_db()
    assert order.status == Order.Status.CANCELLED
    assert order.payment_status == Order.PaymentStatus.PAID
    assert order.stock_status == Order.StockStatus.RELEASED
    assert Product.objects.get(pk=product.pk).stock == 10
    payment = Payment.objects.get()
    assert payment.review_status == Payment.ReviewStatus.FLAGGED
    assert payment.review_reason == Payment.ReviewReason.PAID_ORDER_CANCELLED


@pytest.mark.django_db
def test_an_unpaid_payhere_order_cannot_start_processing():
    order, _ = make_payhere_order()
    with pytest.raises(order_services.InvalidTransition):
        order_services.update_order_status(order, Order.Status.PROCESSING)
    receive_and_process(order)
    order_services.update_order_status(order, Order.Status.PROCESSING)
    order.refresh_from_db()
    assert order.status == Order.Status.PROCESSING
