"""Dashboard home: today's figures and the low-stock list (see
docs/ARCHITECTURE.md, "Staff dashboard and roles"). Reading this page
changes nothing.
"""

from apps.catalog import selectors as catalog_selectors
from apps.core.dashboard.decorators import staff_group_required
from apps.core.dashboard.utils import render_manage
from apps.orders import selectors as order_selectors
from apps.payments.models import Payment


@staff_group_required
def home(request):
    sales = order_selectors.daily_sales_summary()
    context = {
        "today_order_count": sales["order_count"],
        "today_revenue": sales["revenue"],
        "currency": sales["currency"],
        "pending_orders_count": order_selectors.pending_orders_count(),
        "flagged_payments_count": Payment.objects.filter(review_status=Payment.ReviewStatus.FLAGGED).count(),
        "low_stock_products": catalog_selectors.low_stock_products(),
    }
    return render_manage(request, "manage/dashboard.html", context)
