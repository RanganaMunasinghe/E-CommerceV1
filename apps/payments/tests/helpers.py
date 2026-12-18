"""Builders for payment tests. Notifications are signed with the fake
merchant secret from the root conftest.py, exactly as PayHere signs them;
no test ever calls PayHere."""

import hashlib
from datetime import timedelta

from django.contrib.auth.models import Group
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.roles import SHOP_MANAGER, STAFF
from apps.cart import services as cart_services
from apps.cart.models import Cart
from apps.catalog.tests.helpers import make_category, make_product
from apps.orders import services as order_services
from apps.orders.models import Order
from apps.payments import payhere, services
from conftest import FAKE_MERCHANT_ID, FAKE_MERCHANT_SECRET

ADDRESS = {
    "full_name": "Nimal Perera",
    "phone": "0771234567",
    "line1": "12 Main Street",
    "line2": "",
    "city": "Kandy",
    "district": "Kandy",
}


def md5_upper(text):
    return hashlib.md5(text.encode()).hexdigest().upper()


def notification_data(order, *, status_code=2, payment_id="320025071278", amount=None, currency=None,
                      merchant_id=FAKE_MERCHANT_ID, secret=FAKE_MERCHANT_SECRET):
    """A PayHere notify POST body, signed with the documented md5sig formula."""
    amount_text = amount if amount is not None else payhere.format_amount(order.total)
    currency = currency or order.currency
    signature = md5_upper(
        f"{merchant_id}{order.order_number}{amount_text}{currency}{status_code}{md5_upper(secret)}"
    )
    return {
        "merchant_id": merchant_id,
        "order_id": order.order_number,
        "payment_id": payment_id,
        "payhere_amount": amount_text,
        "payhere_currency": currency,
        "status_code": str(status_code),
        "md5sig": signature,
        "method": "VISA",
        "status_message": "Successfully completed the payment.",
        "custom_1": "",
        "custom_2": "",
    }


def make_payhere_order(slug="green-tea", *, quantity=2, units=10, price="100.00", placed_at=None, email="guest@example.com"):
    """A PayHere order awaiting payment. Stock: units - quantity."""
    category = make_category(f"Cat {slug}", f"cat-{slug}")
    product = make_product(category, slug, price=price, units=units)
    cart = Cart.objects.create(session_key=f"session-{slug}")
    cart_services.add_item(cart, product.id, quantity)
    order = order_services.place_order(
        cart,
        address=ADDRESS,
        payment_method=Order.PaymentMethod.PAYHERE,
        guest_email=email,
        now=placed_at or timezone.now(),
    )
    return order, product


def make_overdue(order, *, seconds_past=120):
    """Move an order's deadline into the past without touching anything else."""
    due = timezone.now() - timedelta(seconds=seconds_past)
    Order.objects.filter(pk=order.pk).update(payment_due_at=due, placed_at=due - timedelta(minutes=30))
    order.refresh_from_db()
    return order


def receive_and_process(order, *, received_at=None, **kwargs):
    notification = services.receive_notification(
        notification_data(order, **kwargs), received_at=received_at or timezone.now()
    )
    return services.process_notification(notification.pk)


def make_user(email, group=None):
    user = User.objects.create_user(email=email, password="a-strong-pass-123", is_staff=group is not None)
    if group:
        user.groups.add(Group.objects.get(name=group))
    return user


def shop_manager():
    return make_user("manager@example.com", SHOP_MANAGER)


def staff_member():
    return make_user("staff@example.com", STAFF)
