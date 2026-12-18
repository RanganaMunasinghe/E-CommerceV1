"""'Download my data': everything this shop holds about one signed-in
customer, as JSON-ready plain values. Only rows linked to that user account
are included. Guest orders placed earlier with the same email are not,
because an email address alone does not prove who is asking."""

from django.utils import timezone

from apps.orders.models import Address, Order
from apps.privacy.models import ConsentRecord


def _dt(value):
    return value.isoformat() if value else None


def _money(value):
    # Decimal as a string, never a float.
    return str(value) if value is not None else None


def export_user_data(user):
    orders = Order.objects.filter(user=user).prefetch_related("items", "payments").order_by("placed_at")
    return {
        "exported_at": _dt(timezone.now()),
        "account": {
            "email": user.email,
            "full_name": user.full_name,
            "date_joined": _dt(user.date_joined),
            "last_login": _dt(user.last_login),
        },
        "addresses": [
            {
                "full_name": a.full_name,
                "phone": a.phone,
                "line1": a.line1,
                "line2": a.line2,
                "city": a.city,
                "district": a.district,
                "province": a.province,
                "is_default": a.is_default,
                "created_at": _dt(a.created_at),
            }
            for a in Address.objects.filter(user=user).order_by("created_at")
        ],
        "orders": [_order(order) for order in orders],
        "consents": [
            {
                "purpose": c.purpose,
                "granted": c.granted,
                "policy_version": c.policy_version,
                "source": c.source,
                "created_at": _dt(c.created_at),
            }
            for c in ConsentRecord.objects.filter(user=user).order_by("created_at")
        ],
    }


def _order(order):
    return {
        "order_number": order.order_number,
        "placed_at": _dt(order.placed_at),
        "status": order.status,
        "payment_method": order.payment_method,
        "payment_status": order.payment_status,
        "currency": order.currency,
        "subtotal": _money(order.subtotal),
        "delivery_fee": _money(order.delivery_fee),
        "total": _money(order.total),
        "shipping": {
            "full_name": order.shipping_full_name,
            "phone": order.shipping_phone,
            "line1": order.shipping_line1,
            "line2": order.shipping_line2,
            "city": order.shipping_city,
            "district": order.shipping_district,
            "province": order.shipping_province,
        },
        "items": [
            {"product_name": i.product_name, "unit_price": _money(i.unit_price), "quantity": i.quantity}
            for i in order.items.all()
        ],
        # Read through the reverse relation, so privacy needs no import from payments.
        # Staff review notes are internal and left out.
        "payments": [
            {
                "payment_id": p.payment_id,
                "status": p.status,
                "amount": _money(p.amount),
                "currency": p.currency,
                "method": p.method,
                "created_at": _dt(p.created_at),
            }
            for p in order.payments.all()
        ],
    }
