"""The cart page. Reading it changes nothing; all cart writes go through the API."""

from django.conf import settings
from django.shortcuts import render

from apps.cart.services import get_or_create_cart


def cart_page(request):
    cart = get_or_create_cart(request)
    items = list(cart.items.select_related("product").order_by("id"))
    for item in items:
        item.line_total = item.product.price * item.quantity
    subtotal = sum((item.line_total for item in items), start=0)
    return render(
        request,
        "cart/cart.html",
        {
            "items": items,
            "subtotal": subtotal,
            "reservation_minutes": settings.CART_RESERVATION_MINUTES,
        },
    )
