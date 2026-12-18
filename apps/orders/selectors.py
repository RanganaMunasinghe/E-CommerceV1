"""Read-only order queries for the staff dashboard and the admin API.

Reading never changes an order or its stock.
"""

from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.core.models import SiteSettings
from apps.orders.models import Order


def daily_sales_summary(day=None):
    day = day or timezone.localdate()
    # Unpaid PayHere orders are only awaiting payment, so they are not sales yet.
    counted = (
        Order.objects.filter(placed_at__date=day)
        .exclude(status=Order.Status.CANCELLED)
        .exclude(payment_method=Order.PaymentMethod.PAYHERE, payment_status=Order.PaymentStatus.UNPAID)
    )
    totals = counted.aggregate(order_count=Count("id"), revenue=Sum("total"))
    return {
        "date": day,
        "order_count": totals["order_count"] or 0,
        "revenue": totals["revenue"] or Decimal("0"),
        "currency": SiteSettings.load().currency,
    }


def pending_orders_count():
    return Order.objects.filter(status=Order.Status.PENDING).count()


def filter_orders(*, status=None, date_from=None, date_to=None, search=None):
    queryset = Order.objects.prefetch_related("items").order_by("-placed_at")
    if status:
        queryset = queryset.filter(status=status)
    if date_from:
        queryset = queryset.filter(placed_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(placed_at__date__lte=date_to)
    if search:
        queryset = queryset.filter(
            Q(order_number__icontains=search) | Q(guest_email__icontains=search) | Q(user__email__icontains=search)
        )
    return queryset
