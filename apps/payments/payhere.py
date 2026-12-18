"""PayHere Checkout API: URLs, the checkout hash and the notification signature.

Written from https://support.payhere.lk/api-&-mobile-sdk/checkout-api
(re-read 18 December 2026):

    hash   = UPPER(md5(merchant_id + order_id + amount + currency + UPPER(md5(merchant_secret))))
    md5sig = UPPER(md5(merchant_id + order_id + payhere_amount + payhere_currency
                       + status_code + UPPER(md5(merchant_secret))))

The amount in the checkout hash is formatted with two decimals and no
thousands separator (the PHP sample uses number_format($amount, 2, '.', '')).
The hash is only ever built here, on the server: the merchant secret never
reaches a browser. MD5 is PayHere's choice, not ours; it is used only
because the protocol requires it.
"""

import hashlib
import hmac
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings

SANDBOX_CHECKOUT_URL = "https://sandbox.payhere.lk/pay/checkout"
# "www" is required on live, or PayHere answers with error PH-0022.
LIVE_CHECKOUT_URL = "https://www.payhere.lk/pay/checkout"

#: Currencies the Checkout API accepts.
SUPPORTED_CURRENCIES = {"LKR", "USD"}

STATUS_SUCCESS = 2
STATUS_PENDING = 0
STATUS_CANCELLED = -1
STATUS_FAILED = -2
STATUS_CHARGEBACK = -3
KNOWN_STATUS_CODES = {STATUS_SUCCESS, STATUS_PENDING, STATUS_CANCELLED, STATUS_FAILED, STATUS_CHARGEBACK}


def checkout_url():
    return SANDBOX_CHECKOUT_URL if settings.PAYHERE_SANDBOX else LIVE_CHECKOUT_URL


def is_configured():
    return bool(settings.PAYHERE_MERCHANT_ID and settings.PAYHERE_MERCHANT_SECRET)


def is_available(currency):
    """PayHere can be offered at checkout: credentials set and the shop currency supported."""
    return is_configured() and currency in SUPPORTED_CURRENCIES


def format_amount(amount):
    """Two decimals, '.' separator, no thousands separator: 1234.5 -> '1234.50'."""
    return str(Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _md5_upper(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest().upper()


def _hashed_secret():
    return _md5_upper(settings.PAYHERE_MERCHANT_SECRET)


def checkout_hash(order_id, amount, currency):
    return _md5_upper(f"{settings.PAYHERE_MERCHANT_ID}{order_id}{format_amount(amount)}{currency}{_hashed_secret()}")


def notification_signature(merchant_id, order_id, payhere_amount, payhere_currency, status_code):
    """md5sig as PayHere computes it. Every value is the exact string that was
    posted, so a re-formatted amount can never make a forged signature match."""
    return _md5_upper(f"{merchant_id}{order_id}{payhere_amount}{payhere_currency}{status_code}{_hashed_secret()}")


def signature_is_valid(data):
    expected = notification_signature(
        data.get("merchant_id", ""),
        data.get("order_id", ""),
        data.get("payhere_amount", ""),
        data.get("payhere_currency", ""),
        data.get("status_code", ""),
    )
    return hmac.compare_digest(expected, data.get("md5sig", "").upper())


def _split_name(full_name):
    parts = full_name.strip().split(None, 1)
    first = parts[0] if parts else ""
    last = parts[1] if len(parts) > 1 else first
    return first, last


def checkout_fields(order, *, email, return_url, cancel_url, notify_url):
    """The POST fields for the PayHere checkout form, in the documented names.

    PayHere requires first_name, last_name, email, phone, address, city and
    country; they come from the order's shipping copy.
    """
    first_name, last_name = _split_name(order.shipping_full_name)
    address = order.shipping_line1 + (f", {order.shipping_line2}" if order.shipping_line2 else "")
    return {
        "merchant_id": settings.PAYHERE_MERCHANT_ID,
        "return_url": return_url,
        "cancel_url": cancel_url,
        "notify_url": notify_url,
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "phone": order.shipping_phone,
        "address": address,
        "city": order.shipping_city,
        "country": "Sri Lanka",
        "order_id": order.order_number,
        "items": f"Order {order.order_number}",
        "currency": order.currency,
        "amount": format_amount(order.total),
        "hash": checkout_hash(order.order_number, order.total, order.currency),
    }
