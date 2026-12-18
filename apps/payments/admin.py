from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin
from apps.payments.models import Payment, PaymentLookup, PaymentNotification


# Read-only: payments change only through the webhook, expiry and the
# dashboard's payment review, so no admin edit can bypass those rules.
@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdmin):
    list_display = ("payment_id", "order", "status", "amount", "currency", "review_status", "review_reason")
    list_filter = ("status", "review_status", "review_reason", "source")
    search_fields = ("payment_id", "order__order_number")


@admin.register(PaymentNotification)
class PaymentNotificationAdmin(ReadOnlyAdmin):
    list_display = (
        "payhere_payment_id", "order", "status_code", "received_at", "processed_at", "outcome", "delivery_count",
    )
    list_filter = ("status_code", "outcome")
    search_fields = ("payhere_payment_id", "order__order_number")


@admin.register(PaymentLookup)
class PaymentLookupAdmin(ReadOnlyAdmin):
    list_display = ("order", "created_at", "outcome", "detail")
    list_filter = ("outcome",)
