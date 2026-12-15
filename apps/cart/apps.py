from django.apps import AppConfig


class CartConfig(AppConfig):
    name = "apps.cart"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from apps.cart import signals  # noqa: F401
