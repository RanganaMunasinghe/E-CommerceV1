"""Order service layer: the only code that places or cancels an order.

Checkout runs inside one transaction.atomic() block and follows the lock
order in docs/ARCHITECTURE.md: the cart row, then its item rows (ascending
by id, via apps.cart.services.lock_cart_and_items), then the product rows
(ascending by id). No Order row exists yet to lock at that point. Cancelling
locks the Order row first, then the product rows, skipping the cart and
payment steps this order has none of.

Checkout converts each still-valid HELD cart item straight into an OrderItem
without touching stock again. An item whose hold has expired is released and
reserved again in the same transaction (see apps.cart.services.add_item for
the same pattern on a single item); if that fails, or if any item cannot be
reserved, nothing is written at all: the whole transaction rolls back and no
order is created.
"""

from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.cart import services as cart_services
from apps.catalog import stock
from apps.catalog.models import Product
from apps.core.models import SiteSettings
from apps.orders.constants import DISTRICT_TO_PROVINCE
from apps.orders.delivery import delivery_fee
from apps.orders.emails import send_order_confirmation
from apps.orders.models import Address, Order, OrderItem
from apps.orders.signals import order_cancelling

ORDER_NUMBER_ATTEMPTS = 10

#: An unpaid PayHere order holds its stock for exactly this long from placement, never refreshed.
PAYHERE_HOLD = timedelta(minutes=30)


class EmptyCart(Exception):
    """The cart has nothing left to check out (already empty, or already checked out)."""


class ItemsUnavailable(Exception):
    """One or more cart items could not be reserved. Nothing was changed."""

    def __init__(self, unavailable):
        self.unavailable = unavailable  # list of {"product": Product, "requested": int, "available": int}
        names = ", ".join(f"{u['product'].name} ({u['available']} left)" for u in unavailable)
        super().__init__(f"Not enough stock for: {names}")


class CannotCancel(Exception):
    """This order is not in a state that can be cancelled."""


class InvalidTransition(Exception):
    """This order status change is not allowed from the order's current status."""

    def __init__(self, from_status, to_status):
        self.from_status = from_status
        self.to_status = to_status
        super().__init__(f"Cannot move an order from {from_status} to {to_status}.")


def _order_number_prefix(moment):
    return f"ORD-{moment:%Y%m%d}-"


def _next_order_number(moment):
    prefix = _order_number_prefix(moment)
    last = (
        Order.objects.filter(order_number__startswith=prefix)
        .order_by("-order_number")
        .values_list("order_number", flat=True)
        .first()
    )
    sequence = int(last[len(prefix):]) + 1 if last else 1
    return f"{prefix}{sequence:04d}"


def _create_order(now, **fields):
    """Create the Order row with a race-safe order number.

    Two checkouts in the same transaction-free instant could compute the same
    "next" number; the unique constraint on order_number catches that, and
    each attempt runs in its own savepoint so a collision only retries the
    number, not the whole checkout.
    """
    for _ in range(ORDER_NUMBER_ATTEMPTS):
        order_number = _next_order_number(now)
        try:
            with transaction.atomic():
                return Order.objects.create(order_number=order_number, **fields)
        except IntegrityError:
            continue
    raise RuntimeError("Could not generate a unique order number.")


def place_order(cart, *, address, payment_method=Order.PaymentMethod.COD, user=None, guest_email="", now=None):
    """Check out a cart into an Order. `address` is a dict with the shipping
    fields (full_name, phone, line1, line2, city, district).

    COD: stock COMMITTED at once, no payment deadline, confirmation emailed now.
    PayHere: stock HELD until payment_due_at (placed_at + 30 minutes, never
    refreshed); the confirmation email is sent only once payment is confirmed.
    """
    now = now or timezone.now()
    is_payhere = payment_method == Order.PaymentMethod.PAYHERE
    with transaction.atomic():
        cart, items_by_product = cart_services.lock_cart_and_items(cart)
        if not items_by_product:
            raise EmptyCart()

        products = {
            product.id: product
            for product in Product.objects.select_for_update().filter(id__in=items_by_product).order_by("id")
        }

        unavailable = []
        order_lines = []  # (item, product, quantity)
        for product_id in sorted(items_by_product):
            item = items_by_product[product_id]
            product = products[product_id]

            if item.hold_status != item.HoldStatus.HELD:
                unavailable.append({"product": product, "requested": item.quantity, "available": product.stock})
                continue

            if not item.expires_at or item.expires_at <= now:
                # The hold expired but has not been cleaned up yet: release it
                # ourselves and try to reserve the same quantity again, same
                # as apps.cart.services.add_item does for one item.
                stock.release(product, item.quantity, user=user, note="checkout_expired_release")
                try:
                    stock.reserve(product, item.quantity, user=user, note="checkout_reserve_again")
                except stock.InsufficientStock:
                    unavailable.append({"product": product, "requested": item.quantity, "available": product.stock})
                    continue

            order_lines.append((item, product, item.quantity))

        if unavailable:
            raise ItemsUnavailable(unavailable)

        subtotal = sum((product.price * quantity for _, product, quantity in order_lines), start=Decimal("0"))
        district = address["district"]
        # Raises DeliveryUnavailable, which rolls back everything above.
        fee = delivery_fee(district, subtotal)

        order = _create_order(
            now,
            user=user,
            guest_email=guest_email or "",
            payment_method=payment_method,
            payment_status=Order.PaymentStatus.UNPAID,
            stock_status=Order.StockStatus.HELD if is_payhere else Order.StockStatus.COMMITTED,
            placed_at=now,
            payment_due_at=now + PAYHERE_HOLD if is_payhere else None,
            currency=SiteSettings.load().currency,
            subtotal=subtotal,
            delivery_fee=fee,
            total=subtotal + fee,
            shipping_full_name=address["full_name"],
            shipping_phone=address["phone"],
            shipping_line1=address["line1"],
            shipping_line2=address.get("line2", ""),
            shipping_city=address["city"],
            shipping_district=district,
            shipping_province=DISTRICT_TO_PROVINCE[district],
        )

        for item, product, quantity in order_lines:
            OrderItem.objects.create(
                order=order, product=product, product_name=product.name, unit_price=product.price, quantity=quantity
            )
            item.hold_status = item.HoldStatus.TRANSFERRED
            item.save(update_fields=["hold_status"])

        cart.items.all().delete()
        if not is_payhere:
            transaction.on_commit(lambda: send_order_confirmation(order))

    return order


#: Statuses a customer may cancel from, versus staff (see docs/ARCHITECTURE.md, "Cancellation").
CUSTOMER_CANCELLABLE_STATUSES = {Order.Status.PENDING}
STAFF_CANCELLABLE_STATUSES = {Order.Status.PENDING, Order.Status.PROCESSING}

#: Ordinary (non-cancel) staff transitions (see docs/ARCHITECTURE.md, "Valid transitions").
STAFF_STATUS_TRANSITIONS = {
    Order.Status.PENDING: Order.Status.PROCESSING,
    Order.Status.PROCESSING: Order.Status.SHIPPED,
    Order.Status.SHIPPED: Order.Status.DELIVERED,
}


def cancel_order(order, *, by=Order.CancelReason.CUSTOMER):
    """Cancel an order and release its stock exactly once.

    Customers may only cancel while PENDING; staff may also cancel a
    PROCESSING order. A second concurrent cancel re-checks status under the
    row lock and finds it already CANCELLED, so stock is released only once.
    """
    allowed_statuses = STAFF_CANCELLABLE_STATUSES if by == Order.CancelReason.STAFF else CUSTOMER_CANCELLABLE_STATUSES
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.status not in allowed_statuses:
            raise CannotCancel(order.status)
        cancel_locked_order(order, reason=by)
    return order


def cancel_locked_order(order, *, reason):
    """Cancel an order the caller has already locked (select_for_update) and
    re-checked, inside the caller's transaction. Shared by cancel_order and
    the payments app's expiry, so stock is released by one code path only.

    The payment status is never changed here: a PAID order stays PAID after
    cancelling (refunds are arranged by hand; see ROADMAP.md, confirmed
    decision 1). The order_cancelling signal lets payments flag that case.
    """
    order_cancelling.send(sender=Order, order=order, reason=reason)

    if order.stock_status != Order.StockStatus.RELEASED:
        items = list(order.items.order_by("product_id"))
        product_ids = sorted({item.product_id for item in items})
        products = {
            product.id: product
            for product in Product.objects.select_for_update().filter(id__in=product_ids).order_by("id")
        }
        note = "payment_expired" if reason == Order.CancelReason.PAYMENT_EXPIRED else "order_cancelled"
        for item in items:
            stock.release(products[item.product_id], item.quantity, note=note)

    order.status = Order.Status.CANCELLED
    order.cancel_reason = reason
    order.stock_status = Order.StockStatus.RELEASED
    order.save(update_fields=["status", "cancel_reason", "stock_status", "updated_at"])
    return order


def advance_order_status(order, new_status):
    """Move an order forward: PENDING->PROCESSING->SHIPPED->DELIVERED.

    Locks the order row and re-checks its status under the lock, so two
    staff changing the same order at once cannot both succeed (see
    docs/ARCHITECTURE.md, "Lock order"). A PayHere order may only start
    PROCESSING once it is PAID.
    """
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if STAFF_STATUS_TRANSITIONS.get(order.status) != new_status:
            raise InvalidTransition(order.status, new_status)
        if (
            new_status == Order.Status.PROCESSING
            and order.payment_method == Order.PaymentMethod.PAYHERE
            and order.payment_status != Order.PaymentStatus.PAID
        ):
            raise InvalidTransition(order.status, new_status)
        order.status = new_status
        order.save(update_fields=["status", "updated_at"])
    return order


def update_order_status(order, new_status, *, by=Order.CancelReason.STAFF):
    """Single entry point for staff and API-key order status changes.

    Dispatches to cancel_order (for CANCELLED) or advance_order_status (for
    every other legal move), so the dashboard and the admin API share one
    rule set and one error.
    """
    if new_status == Order.Status.CANCELLED:
        try:
            return cancel_order(order, by=by)
        except CannotCancel:
            raise InvalidTransition(order.status, new_status)
    return advance_order_status(order, new_status)


def save_address(user, data, *, address_id=None):
    """Create or update one of a user's saved addresses."""
    if address_id is not None:
        address = Address.objects.get(pk=address_id, user=user)
        for field, value in data.items():
            setattr(address, field, value)
        address.save()
        return address
    return Address.objects.create(user=user, **data)


def set_default_address(user, address):
    """Mark one of a customer's saved addresses as the one to use first at
    checkout, unmarking any other. Only one address per user may be default."""
    with transaction.atomic():
        Address.objects.filter(user=user).exclude(pk=address.pk).update(is_default=False)
        address.is_default = True
        address.save(update_fields=["is_default", "updated_at"])
    return address
