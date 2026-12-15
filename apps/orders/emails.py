"""Order confirmation email. A failure here must not undo a placed order
(see docs/ARCHITECTURE.md), so it is sent after the order is committed and
any error is logged, not raised."""

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


def send_order_confirmation(order):
    recipient = order.user.email if order.user_id else order.guest_email
    if not recipient:
        return
    context = {"order": order, "items": order.items.all()}
    subject = f"Order {order.order_number} confirmed"
    text_body = render_to_string("emails/order_confirmation.txt", context)
    html_body = render_to_string("emails/order_confirmation.html", context)
    try:
        message = EmailMultiAlternatives(subject, text_body, settings.DEFAULT_FROM_EMAIL, [recipient])
        message.attach_alternative(html_body, "text/html")
        message.send()
    except Exception:
        logger.exception("Could not send order confirmation email for %s", order.order_number)
