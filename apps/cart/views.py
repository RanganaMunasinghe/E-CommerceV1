"""The cart page. Reading it changes nothing: no cart or session is created
just by looking; one is only ever created when an item is actually added."""

from decimal import Decimal

from django.conf import settings
from django.shortcuts import render

from apps.cart.services import get_cart


def cart_page(request):
    cart = get_cart(request)
    items = []
    if cart is not None:
        items = list(cart.items.select_related("product").order_by("id"))
        for item in items:
            item.line_total = item.product.price * item.quantity
    subtotal = sum((item.line_total for item in items), start=Decimal("0"))
    return render(
        request,
        "cart/cart.html",
        {
            "items": items,
            "subtotal": subtotal,
            "reservation_minutes": settings.CART_RESERVATION_MINUTES,
        },
    )
