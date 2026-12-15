"""Read-only customer queries for the staff dashboard."""

from django.db.models import Count

from apps.accounts.models import User


def customers_with_order_counts():
    return User.objects.filter(is_staff=False).annotate(order_count=Count("orders")).order_by("-date_joined")
