"""Order management for /manage/ (see docs/ARCHITECTURE.md, "Staff
dashboard and roles"). Orders: view, update status, cancel PENDING or
PROCESSING — both Staff and Shop Manager.
"""

from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.core.audit import record_for_user
from apps.core.dashboard.decorators import staff_group_required
from apps.core.dashboard.utils import render_manage
from apps.orders import selectors, services
from apps.orders.models import Order

PAGE_SIZE = 25


@staff_group_required
def order_list(request):
    orders = selectors.filter_orders(
        status=request.GET.get("status") or None,
        date_from=request.GET.get("date_from") or None,
        date_to=request.GET.get("date_to") or None,
        search=request.GET.get("search") or None,
    )
    page = Paginator(orders, PAGE_SIZE).get_page(request.GET.get("page"))
    return render_manage(
        request,
        "manage/orders/list.html",
        {"page_obj": page, "statuses": Order.Status.choices, "query_params": request.GET.urlencode()},
    )


@staff_group_required
def order_detail(request, order_number):
    order = get_object_or_404(Order.objects.prefetch_related("items", "payments"), order_number=order_number)
    return render_manage(
        request,
        "manage/orders/detail.html",
        {"order": order, "next_statuses": sorted(_available_next_statuses(order))},
    )


def _available_next_statuses(order):
    next_status = services.STAFF_STATUS_TRANSITIONS.get(order.status)
    unpaid_payhere = (
        order.payment_method == Order.PaymentMethod.PAYHERE and order.payment_status != Order.PaymentStatus.PAID
    )
    if next_status == Order.Status.PROCESSING and unpaid_payhere:
        next_status = None
    options = {next_status} if next_status else set()
    if order.status in services.STAFF_CANCELLABLE_STATUSES:
        options.add(Order.Status.CANCELLED)
    options.discard(None)
    return options


@staff_group_required
@require_POST
def order_update_status(request, order_number):
    order = get_object_or_404(Order, order_number=order_number)
    new_status = request.POST.get("status")
    try:
        order = services.update_order_status(order, new_status, by=Order.CancelReason.STAFF)
    except services.InvalidTransition as exc:
        messages.error(request, f"Cannot move this order from {exc.from_status} to {exc.to_status}.")
    else:
        record_for_user(
            request.user,
            action="order.status_changed",
            target_type="Order",
            target_id=order.order_number,
            details={"to": new_status},
        )
        messages.success(request, f"Order {order.order_number} is now {order.status}.")
    return redirect("dashboard_order_detail", order_number=order_number)
