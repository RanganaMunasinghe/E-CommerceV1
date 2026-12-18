"""PayHere payment services. See docs/ARCHITECTURE.md, "PayHere".

Three separate steps:

1. receive_notification: verify and store a notification in its own short
   transaction, with the server receipt time taken by the caller first.
2. process_notification: in a second transaction, lock the order, then the
   payment, then the notification, and apply the outcome exactly once.
   The deadline is judged by received_at, never by the current time.
3. expire_unpaid_orders: process anything left unprocessed, cancel PayHere
   orders still unpaid 60 seconds after their deadline (releasing stock
   once), and only after every release is committed, look expired orders
   up with the Retrieval API.

Nothing here restores an order or refunds a payment on its own. Only a Shop
Manager can restore an expired order or record a refund decision, and both
are audit logged.
"""

import logging
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from apps.accounts.roles import is_shop_manager
from apps.catalog import stock
from apps.catalog.models import Product
from apps.core.audit import record_for_user
from apps.orders.emails import send_order_confirmation
from apps.orders.models import Order
from apps.orders.services import cancel_locked_order
from apps.payments import payhere, retrieval
from apps.payments.models import Payment, PaymentLookup, PaymentNotification

logger = logging.getLogger(__name__)

#: Expiry waits this long after payment_due_at, so an on-time notification
#: still being saved (web requests end after at most 30 seconds) is never
#: overtaken by the release. The 30-minute deadline itself does not move.
EXPIRY_SAFETY_MARGIN = timedelta(seconds=60)

REQUIRED_FIELDS = (
    "merchant_id", "order_id", "payment_id", "payhere_amount", "payhere_currency", "status_code", "md5sig",
)

STATUS_BY_CODE = {
    payhere.STATUS_SUCCESS: Payment.Status.SUCCESS,
    payhere.STATUS_PENDING: Payment.Status.PENDING,
    payhere.STATUS_CANCELLED: Payment.Status.CANCELLED,
    payhere.STATUS_FAILED: Payment.Status.FAILED,
    payhere.STATUS_CHARGEBACK: Payment.Status.CHARGEBACK,
}
# A later, weaker status never overwrites a stronger one, since PayHere does
# not promise delivery order: a "pending" arriving after "success" is ignored.
_STATUS_RANK = {Payment.Status.CHARGEBACK: 3, Payment.Status.SUCCESS: 2}


class InvalidNotification(Exception):
    """Rejected before anything was stored: bad signature, wrong merchant, unknown order or bad data."""


class ReviewError(Exception):
    """A payment review action is not allowed in the payment's or order's current state."""


class RestoreUnavailable(ReviewError):
    """At least one item could not be reserved again. Nothing was changed."""


def _awaiting_payment(order):
    return (
        order.status == Order.Status.PENDING
        and order.payment_status == Order.PaymentStatus.UNPAID
        and order.stock_status == Order.StockStatus.HELD
    )


# --- 1. Receipt -----------------------------------------------------------


def receive_notification(data, *, received_at):
    """Verify a PayHere notification and store it. Returns the PaymentNotification.

    A repeat of the same (payment_id, status_code) only increases
    delivery_count; the first received_at is kept.
    """
    if not payhere.is_configured():
        raise InvalidNotification("PayHere is not configured")
    missing = [name for name in REQUIRED_FIELDS if not str(data.get(name, "")).strip()]
    if missing:
        raise InvalidNotification(f"Missing fields: {', '.join(missing)}")
    if not payhere.signature_is_valid(data):
        raise InvalidNotification("Signature does not match")
    if data["merchant_id"] != settings.PAYHERE_MERCHANT_ID:
        raise InvalidNotification("Unknown merchant")
    try:
        status_code = int(data["status_code"])
        amount = Decimal(data["payhere_amount"])
    except (ValueError, InvalidOperation):
        raise InvalidNotification("Malformed status code or amount") from None
    if status_code not in payhere.KNOWN_STATUS_CODES:
        raise InvalidNotification(f"Unknown status code {status_code}")
    order = Order.objects.filter(order_number=data["order_id"], payment_method=Order.PaymentMethod.PAYHERE).first()
    if order is None:
        raise InvalidNotification("Unknown order")

    payment_id = data["payment_id"].strip()[:64]
    try:
        with transaction.atomic():
            return PaymentNotification.objects.create(
                order=order,
                payhere_payment_id=payment_id,
                status_code=status_code,
                amount=amount,
                currency=data["payhere_currency"][:3],
                method=str(data.get("method", ""))[:20],
                status_message=str(data.get("status_message", ""))[:255],
                received_at=received_at,
            )
    except IntegrityError:
        repeat = PaymentNotification.objects.filter(payhere_payment_id=payment_id, status_code=status_code)
        repeat.update(delivery_count=F("delivery_count") + 1)
        return repeat.get()


# --- 2. Processing --------------------------------------------------------


def process_notification(notification_id):
    """Apply one stored notification exactly once. Safe to call repeatedly
    and concurrently: the second caller finds processed_at already set."""
    order_id, payment_id = PaymentNotification.objects.values_list("order_id", "payhere_payment_id").get(
        pk=notification_id
    )
    with transaction.atomic():
        # Lock order: Order, then Payment, then PaymentNotification (docs/ARCHITECTURE.md, "Lock order").
        order = Order.objects.select_for_update().get(pk=order_id)
        payment = Payment.objects.select_for_update().filter(payment_id=payment_id).first()
        notification = PaymentNotification.objects.select_for_update().get(pk=notification_id)
        if notification.processed_at is not None:
            return notification

        new_status = STATUS_BY_CODE[notification.status_code]
        if payment is None:
            payment = Payment(
                order=order,
                payment_id=notification.payhere_payment_id,
                source=Payment.Source.NOTIFY,
                status=new_status,
                amount=notification.amount,
                currency=notification.currency,
                method=notification.method,
            )
        elif _STATUS_RANK.get(new_status, 1) >= _STATUS_RANK.get(payment.status, 1):
            payment.status = new_status

        outcome = PaymentNotification.Outcome.RECORDED
        if notification.status_code == payhere.STATUS_SUCCESS:
            outcome = _apply_success(order, payment, notification)
        elif notification.status_code == payhere.STATUS_CHARGEBACK:
            # Confirmed decision 2: CHARGED_BACK and flag; change nothing else.
            payment.flag(Payment.ReviewReason.CHARGEBACK)
            if payment.confirmed_order and order.payment_status == Order.PaymentStatus.PAID:
                order.payment_status = Order.PaymentStatus.CHARGED_BACK
                order.save(update_fields=["payment_status", "updated_at"])
            outcome = PaymentNotification.Outcome.FLAGGED

        payment.save()
        notification.payment = payment
        notification.processed_at = timezone.now()
        notification.outcome = outcome
        notification.processing_error = ""
        notification.save(update_fields=["payment", "processed_at", "outcome", "processing_error"])
    return notification


def _apply_success(order, payment, notification):
    flagged = PaymentNotification.Outcome.FLAGGED
    if notification.amount != order.total or notification.currency != order.currency:
        payment.flag(Payment.ReviewReason.MISMATCH)
        return flagged
    if payment.confirmed_order:
        return PaymentNotification.Outcome.RECORDED
    if order.payment_status != Order.PaymentStatus.UNPAID:
        payment.flag(Payment.ReviewReason.DUPLICATE)
        return flagged
    in_time = notification.received_at < order.payment_due_at
    if _awaiting_payment(order):
        if not in_time:
            payment.flag(Payment.ReviewReason.LATE)
            return flagged
        order.payment_status = Order.PaymentStatus.PAID
        order.stock_status = Order.StockStatus.COMMITTED
        order.save(update_fields=["payment_status", "stock_status", "updated_at"])
        payment.confirmed_order = True
        transaction.on_commit(lambda: send_order_confirmation(order))
        return PaymentNotification.Outcome.CONFIRMED
    if order.status == Order.Status.CANCELLED and order.cancel_reason == Order.CancelReason.PAYMENT_EXPIRED:
        # In time but already expired should not happen (safety margin); if
        # it does, say so plainly for the Shop Manager rather than "late".
        payment.flag(Payment.ReviewReason.RECEIVED_IN_TIME if in_time else Payment.ReviewReason.LATE)
        return flagged
    payment.flag(Payment.ReviewReason.ORDER_CANCELLED)
    return flagged


def process_notification_safely(notification_id):
    """Process and never raise: a crash leaves the notification stored and
    unprocessed, for the expiry command or a PayHere repeat to pick up."""
    try:
        return process_notification(notification_id)
    except Exception as exc:
        logger.exception("Could not process payment notification %s", notification_id)
        PaymentNotification.objects.filter(pk=notification_id, processed_at__isnull=True).update(
            processing_error=type(exc).__name__
        )
        return None


def flag_paid_order_cancellation(sender, order, reason, **kwargs):
    """order_cancelling receiver. Confirmed decision 1: a cancelled PAID order
    keeps PAID, releases its stock (done by the orders service) and its
    payment is flagged for the Shop Manager. Runs inside the cancelling
    transaction with the Order row already locked."""
    if order.payment_status != Order.PaymentStatus.PAID:
        return
    for payment in Payment.objects.select_for_update().filter(order=order, confirmed_order=True):
        payment.flag(Payment.ReviewReason.PAID_ORDER_CANCELLED)
        payment.save(update_fields=["review_status", "review_reason", "updated_at"])


# --- 3. Expiry ------------------------------------------------------------


def process_pending_notifications():
    """Process every stored, unprocessed notification. Returns how many failed."""
    failures = 0
    pending = PaymentNotification.objects.filter(processed_at__isnull=True).order_by("received_at", "id")
    for notification_id in pending.values_list("id", flat=True):
        if process_notification_safely(notification_id) is None:
            failures += 1
    return failures


def expire_order(order_id, *, now):
    """Cancel one overdue unpaid PayHere order and release its stock, unless
    an in-time success notification is waiting, which is processed first.
    Returns True if the order was expired. Any error rolls everything back,
    so the stock stays held for the next run."""
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order_id)
        if (
            order.payment_method != Order.PaymentMethod.PAYHERE
            or not _awaiting_payment(order)
            or now < order.payment_due_at + EXPIRY_SAFETY_MARGIN
        ):
            return False
        waiting = order.payment_notifications.filter(
            processed_at__isnull=True,
            status_code=payhere.STATUS_SUCCESS,
            received_at__lt=order.payment_due_at,
        ).order_by("received_at", "id")
        for notification_id in waiting.values_list("id", flat=True):
            process_notification(notification_id)
        order.refresh_from_db()
        if not _awaiting_payment(order):
            return False
        cancel_locked_order(order, reason=Order.CancelReason.PAYMENT_EXPIRED)
        return True


def expire_unpaid_orders(*, now=None, lookup=True):
    """The expire_unpaid_orders command. Idempotent; each order is handled
    in its own transaction so one failure does not stop the rest."""
    now = now or timezone.now()
    summary = {"notification_failures": process_pending_notifications(), "expired": 0, "errors": 0}
    overdue = Order.objects.filter(
        payment_method=Order.PaymentMethod.PAYHERE,
        status=Order.Status.PENDING,
        payment_status=Order.PaymentStatus.UNPAID,
        stock_status=Order.StockStatus.HELD,
        payment_due_at__lte=now - EXPIRY_SAFETY_MARGIN,
    ).order_by("payment_due_at", "id")
    for order_id in overdue.values_list("id", flat=True):
        try:
            if expire_order(order_id, now=now):
                summary["expired"] += 1
        except Exception:
            logger.exception("Could not expire order %s; its stock stays held until the next run", order_id)
            summary["errors"] += 1
    # Only now, with every release committed, may anything slow happen.
    if lookup:
        summary["lookups"] = lookup_expired_orders()
    return summary


def _claim_lookup(order):
    try:
        with transaction.atomic():
            return PaymentLookup.objects.create(order=order)
    except IntegrityError:
        return None  # another run already looked this order up


def _finish_lookup(lookup, outcome, detail=""):
    lookup.outcome = outcome
    lookup.detail = detail[:255]
    lookup.save(update_fields=["outcome", "detail"])


def lookup_expired_orders(client=None):
    """Look each payment-expired order up once with the Retrieval API,
    outside any transaction. A lookup never confirms or restores anything;
    a successful payment it finds is recorded and flagged for review."""
    pending = list(
        Order.objects.filter(
            status=Order.Status.CANCELLED,
            cancel_reason=Order.CancelReason.PAYMENT_EXPIRED,
            payment_lookup__isnull=True,
        ).order_by("id")
    )
    counts = {"looked_up": 0, "found": 0, "failed": 0, "skipped": 0}
    if not pending:
        return counts
    configured = client is not None or retrieval.is_configured()
    client = client or retrieval.RetrievalClient()
    for order in pending:
        lookup = _claim_lookup(order)
        if lookup is None:
            continue
        if not configured:
            _finish_lookup(lookup, PaymentLookup.Outcome.SKIPPED)
            counts["skipped"] += 1
            continue
        try:
            payments = client.search(order.order_number)
        except retrieval.RetrievalError as exc:
            logger.warning("Retrieval API lookup failed for order %s: %s", order.order_number, exc)
            _finish_lookup(lookup, PaymentLookup.Outcome.FAILED, str(exc))
            counts["failed"] += 1
            continue
        counts["looked_up"] += 1
        received = [p for p in payments if isinstance(p, dict) and str(p.get("status", "")).upper() == "RECEIVED"]
        if _record_found_payments(order, received):
            counts["found"] += 1
            _finish_lookup(lookup, PaymentLookup.Outcome.FOUND)
        else:
            _finish_lookup(lookup, PaymentLookup.Outcome.NOTHING_FOUND)
    return counts


def _record_found_payments(order, found):
    flagged = 0
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        for item in found:
            payment_id = str(item.get("payment_id") or "").strip()[:64]
            if not payment_id:
                continue
            existing = Payment.objects.select_for_update().filter(payment_id=payment_id).first()
            if existing is not None:
                if existing.review_status != Payment.ReviewStatus.FLAGGED and not existing.confirmed_order:
                    existing.flag(Payment.ReviewReason.FOUND_BY_LOOKUP)
                    existing.save(update_fields=["review_status", "review_reason", "updated_at"])
                    flagged += 1
                continue
            try:
                amount = Decimal(str(item.get("amount")))
            except InvalidOperation:
                amount = Decimal("0")
            method = item.get("payment_method") or {}
            Payment.objects.create(
                order=order,
                payment_id=payment_id,
                source=Payment.Source.RETRIEVAL,
                status=Payment.Status.SUCCESS,
                amount=amount,
                currency=str(item.get("currency") or "")[:3],
                method=str(method.get("method", "") if isinstance(method, dict) else "")[:20],
                review_status=Payment.ReviewStatus.FLAGGED,
                review_reason=Payment.ReviewReason.FOUND_BY_LOOKUP,
            )
            flagged += 1
    return flagged


# --- Payment review (Shop Manager only) -------------------------------------


def _require_shop_manager(user):
    # Enforced here, not only by hiding buttons (docs/ARCHITECTURE.md, "Payment review").
    if not is_shop_manager(user):
        raise PermissionDenied("Only a Shop Manager can decide on a payment.")


def record_decision(payment, *, user, decision, note):
    """Record that a refund should be arranged by hand, or that no action is
    needed. Never moves money: refunds happen outside this application."""
    _require_shop_manager(user)
    if decision not in (Payment.Decision.REFUND_TO_ARRANGE, Payment.Decision.NO_ACTION):
        raise ReviewError("Choose a valid decision.")
    if not note or not note.strip():
        raise ReviewError("A note explaining the decision is required.")
    with transaction.atomic():
        Order.objects.select_for_update().get(pk=payment.order_id)
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        if payment.review_status != Payment.ReviewStatus.FLAGGED:
            raise ReviewError("This payment is not waiting for review.")
        _resolve(payment, decision, note, user)
        record_for_user(
            user,
            action="payment.review_decision",
            target_type="Payment",
            target_id=payment.payment_id,
            details={
                "order": payment.order.order_number,
                "reason": payment.review_reason,
                "decision": decision,
                "note": note.strip(),
            },
        )
    return payment


def _resolve(payment, decision, note, user):
    payment.review_status = Payment.ReviewStatus.RESOLVED
    payment.decision = decision
    payment.decision_note = note.strip()
    payment.decided_by = user
    payment.decided_at = timezone.now()
    payment.save()


def restore_order(payment, *, user, note, payment_verified):
    """Restore an order cancelled by payment expiry, using this flagged,
    successful payment. The Shop Manager must confirm they verified the
    payment in PayHere first. Every item is reserved again atomically: if any
    is unavailable nothing is reserved, the order stays cancelled and the case
    stays flagged."""
    _require_shop_manager(user)
    if not payment_verified:
        raise ReviewError("Confirm that you verified this payment in the PayHere portal first.")
    if not note or not note.strip():
        raise ReviewError("A note explaining the decision is required.")
    try:
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=payment.order_id)
            payment = Payment.objects.select_for_update().get(pk=payment.pk)
            if payment.review_status != Payment.ReviewStatus.FLAGGED or payment.status != Payment.Status.SUCCESS:
                raise ReviewError("Only a flagged, successful payment can restore an order.")
            if payment.amount != order.total or payment.currency != order.currency:
                raise ReviewError("The payment amount or currency does not match the order.")
            if not (
                order.status == Order.Status.CANCELLED
                and order.cancel_reason == Order.CancelReason.PAYMENT_EXPIRED
                and order.payment_status == Order.PaymentStatus.UNPAID
                and order.stock_status == Order.StockStatus.RELEASED
            ):
                raise ReviewError("Only an unpaid order cancelled by payment expiry can be restored.")

            items = list(order.items.order_by("product_id"))
            products = {
                product.id: product
                for product in Product.objects.select_for_update()
                .filter(id__in={item.product_id for item in items})
                .order_by("id")
            }
            unavailable = []
            # Nested transaction: raising here undoes every reservation made in it.
            with transaction.atomic():
                for item in items:
                    try:
                        stock.reserve(products[item.product_id], item.quantity, user=user, note="order_restored")
                    except stock.InsufficientStock:
                        unavailable.append(item.product_name)
                if unavailable:
                    raise RestoreUnavailable(f"Not enough stock for: {', '.join(unavailable)}")

            order.status = Order.Status.PENDING
            order.cancel_reason = ""
            order.payment_status = Order.PaymentStatus.PAID
            order.stock_status = Order.StockStatus.COMMITTED
            order.save(update_fields=["status", "cancel_reason", "payment_status", "stock_status", "updated_at"])
            payment.confirmed_order = True
            _resolve(payment, Payment.Decision.RESTORED, note, user)
            record_for_user(
                user,
                action="payment.order_restored",
                target_type="Order",
                target_id=order.order_number,
                details={"payment": payment.payment_id, "note": note.strip()},
            )
            transaction.on_commit(lambda: send_order_confirmation(order))
    except RestoreUnavailable as exc:
        # The attempt is still a privileged action, so it is logged too.
        record_for_user(
            user,
            action="payment.restore_failed",
            target_type="Order",
            target_id=payment.order.order_number,
            details={"payment": payment.payment_id, "reason": str(exc)},
        )
        raise
    return order
