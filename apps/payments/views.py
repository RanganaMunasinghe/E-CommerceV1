"""PayHere pages: pay, return, cancel, and the notify webhook.

The return page is not proof of payment: PayHere sends no payment status to
it, so it only shows what the database says. Only a verified notification
can mark an order paid.
"""

import logging

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from apps.orders.models import Order
from apps.orders.views import order_for_placing_session
from apps.payments import payhere, services

logger = logging.getLogger(__name__)


def _absolute(path):
    # Built from SITE_URL (.env), the address PayHere can reach (a tunnel or
    # staging host when testing; see docs/ARCHITECTURE.md, "Testing webhooks locally").
    return settings.SITE_URL.rstrip("/") + path


@require_GET
def pay(request, order_number):
    order = order_for_placing_session(request, order_number)
    awaiting = (
        order.payment_method == Order.PaymentMethod.PAYHERE
        and order.status == Order.Status.PENDING
        and order.payment_status == Order.PaymentStatus.UNPAID
        and order.stock_status == Order.StockStatus.HELD
    )
    if not awaiting:
        return redirect("order_confirmation", order_number=order_number)
    if timezone.now() >= order.payment_due_at:
        messages.error(request, "The time to pay for this order has ended. Its items are being released.")
        return redirect("order_confirmation", order_number=order_number)
    if not payhere.is_available(order.currency):
        messages.error(request, "Online payment is not available at the moment. Please contact the shop.")
        return redirect("order_confirmation", order_number=order_number)

    fields = payhere.checkout_fields(
        order,
        email=order.user.email if order.user_id else order.guest_email,
        return_url=_absolute(reverse("payhere_return", args=[order_number])),
        cancel_url=_absolute(reverse("payhere_cancel", args=[order_number])),
        notify_url=_absolute(reverse("payhere_notify")),
    )
    return render(
        request,
        "payments/pay.html",
        {
            "order": order,
            # A list, not the dict: in a template "fields.items" would read PayHere's "items" field.
            "fields": list(fields.items()),
            "checkout_url": payhere.checkout_url(),
            "sandbox": settings.PAYHERE_SANDBOX,
        },
    )


@require_GET
def payment_return(request, order_number):
    order = order_for_placing_session(request, order_number)
    if order.payment_status == Order.PaymentStatus.UNPAID and order.status == Order.Status.PENDING:
        messages.info(
            request,
            "Thank you. We are waiting for PayHere to confirm your payment; this page will show it once confirmed.",
        )
    return redirect("order_confirmation", order_number=order_number)


@require_GET
def payment_cancel(request, order_number):
    order = order_for_placing_session(request, order_number)
    if order.payment_status == Order.PaymentStatus.UNPAID and order.status == Order.Status.PENDING:
        deadline = timezone.localtime(order.payment_due_at).strftime("%H:%M")
        messages.warning(request, f"Payment was not completed. You can try again until {deadline}.")
    return redirect("order_confirmation", order_number=order_number)


@csrf_exempt  # PayHere's server posts here; the md5sig signature is the check instead.
@require_POST
def notify(request):
    # The server's receipt time is the very first thing taken (docs/ARCHITECTURE.md, "Receipt").
    received_at = timezone.now()
    try:
        notification = services.receive_notification(request.POST.dict(), received_at=received_at)
    except services.InvalidNotification as exc:
        # Nothing is stored. Only the order number is logged, never the posted data.
        logger.warning("Rejected PayHere notification for order %r: %s", request.POST.get("order_id", ""), exc)
        return HttpResponseBadRequest("Rejected")
    # Stored and committed: answer 200 even if processing fails; it is retried later.
    services.process_notification_safely(notification.pk)
    return HttpResponse("OK")
