from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin
from apps.orders.models import Address, DeliveryZone, Order, OrderItem, StockMovement


@admin.register(DeliveryZone)
class DeliveryZoneAdmin(admin.ModelAdmin):
    # Fees and on/off only: all 25 districts exist from the start and are never deleted.
    list_display = ("district", "fee", "is_active")
    list_editable = ("fee", "is_active")
    readonly_fields = ("district",)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):
    list_display = ("full_name", "user", "city", "district", "province")
    list_filter = ("province", "district")
    search_fields = ("full_name", "user__email")


@admin.register(OrderItem)
class OrderItemAdmin(ReadOnlyAdmin):
    list_display = ("order", "product_name", "unit_price", "quantity")


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    readonly_fields = ("product", "product_name", "unit_price", "quantity")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(ReadOnlyAdmin):
    # Orders are created by checkout and changed by services, never by editing
    # here, so that status rules and stock release cannot be bypassed.
    list_display = ("order_number", "status", "payment_method", "payment_status", "total", "placed_at")
    list_filter = ("status", "payment_method", "payment_status")
    search_fields = ("order_number", "guest_email")
    inlines = [OrderItemInline]


@admin.register(StockMovement)
class StockMovementAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "product", "change", "reason", "note")
    list_filter = ("reason",)
    search_fields = ("product__name",)
