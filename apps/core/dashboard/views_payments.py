"""Payment review for /manage/ (see docs/ARCHITECTURE.md, "Payment review").

Staff and Shop Manager can view flagged cases. Only a Shop Manager can
restore an expired order or record a decision; the service layer enforces
that again, so a hand-made POST from a Staff account is refused there too.
Nothing is ever restored or refunded automatically.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.core.dashboard.decorators import shop_manager_required, staff_group_required
from apps.core.dashboard.utils import render_manage
from apps.orders.models import Order
from apps.payments import services
from apps.payments.models import Payment

PAGE_SIZE = 25


@staff_group_required
def payment_list(request):
    review_status = request.GET.get("review_status", Payment.ReviewStatus.FLAGGED)
    payments = Payment.objects.select_related("order").order_by("-created_at")
    if review_status:
        payments = payments.filter(review_status=review_status)
    page = Paginator(payments, PAGE_SIZE).get_page(request.GET.get("page"))
    return render_manage(
        request,
        "manage/payments/list.html",
        {"page_obj": page, "review_status": review_status, "review_statuses": Payment.ReviewStatus.choices},
    )


def _can_restore(payment):
    order = payment.order
    return (
        payment.review_status == Payment.ReviewStatus.FLAGGED
        and payment.status == Payment.Status.SUCCESS
        and payment.amount == order.total
        and payment.currency == order.currency
        and order.status == Order.Status.CANCELLED
        and order.cancel_reason == Order.CancelReason.PAYMENT_EXPIRED
        and order.payment_status == Order.PaymentStatus.UNPAID
    )


@staff_group_required
def payment_detail(request, pk):
    payment = get_object_or_404(Payment.objects.select_related("order", "decided_by"), pk=pk)
    return render_manage(
        request,
        "manage/payments/detail.html",
        {
            "payment": payment,
            "order": payment.order,
            "notifications": payment.notifications.order_by("received_at"),
            "can_restore": _can_restore(payment),
            "decisions": [
                (Payment.Decision.REFUND_TO_ARRANGE, Payment.Decision.REFUND_TO_ARRANGE.label),
                (Payment.Decision.NO_ACTION, Payment.Decision.NO_ACTION.label),
            ],
        },
    )


@shop_manager_required
@require_POST
def payment_decide(request, pk):
    payment = get_object_or_404(Payment, pk=pk)
    try:
        services.record_decision(
            payment, user=request.user, decision=request.POST.get("decision", ""), note=request.POST.get("note", "")
        )
    except (services.ReviewError, PermissionDenied) as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Decision recorded.")
    return redirect("dashboard_payment_detail", pk=pk)


@shop_manager_required
@require_POST
def payment_restore(request, pk):
    payment = get_object_or_404(Payment, pk=pk)
    try:
        order = services.restore_order(
            payment,
            user=request.user,
            note=request.POST.get("note", ""),
            payment_verified=request.POST.get("payment_verified") == "on",
        )
    except (services.ReviewError, PermissionDenied) as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Order {order.order_number} was restored and marked paid.")
    return redirect("dashboard_payment_detail", pk=pk)
