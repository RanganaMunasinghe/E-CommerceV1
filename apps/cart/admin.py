from django.contrib import admin

from apps.cart.models import Cart, CartItem
from apps.core.admin import ReadOnlyAdmin


@admin.register(Cart)
class CartAdmin(ReadOnlyAdmin):
    list_display = ("id", "user", "updated_at")


@admin.register(CartItem)
class CartItemAdmin(ReadOnlyAdmin):
    # Reservations change only through the cart services and the stock service.
    list_display = ("cart", "product", "quantity", "hold_status", "reserved_until")
    list_filter = ("hold_status",)
