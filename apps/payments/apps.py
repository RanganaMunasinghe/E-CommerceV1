from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    name = "apps.payments"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from apps.orders.signals import order_cancelling
        from apps.payments.services import flag_paid_order_cancellation

        order_cancelling.connect(flag_paid_order_cancellation, dispatch_uid="payments_flag_paid_order_cancellation")
