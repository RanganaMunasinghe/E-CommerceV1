"""'Delete my account' and guest-data retention, done as anonymisation.

Orders are never deleted (see CLAUDE.md): their number, items, prices,
totals, currency, status and district stay, so sales figures and accounting
are unchanged. Names, phone numbers, street addresses and emails are
replaced with placeholders.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core import audit
from apps.orders.models import Address, Order
from apps.privacy.models import ConsentRecord

REMOVED = "Removed"
ANONYMISED_DOMAIN = "anonymised.invalid"  # .invalid can never be a real address (RFC 2606)

# An order on its way to the customer still needs the real address.
ACTIVE_STATUSES = [Order.Status.PENDING, Order.Status.PROCESSING, Order.Status.SHIPPED]
FINISHED_STATUSES = [Order.Status.DELIVERED, Order.Status.CANCELLED]


class CannotAnonymise(Exception):
    pass


SHIPPING_PLACEHOLDERS = {
    "shipping_full_name": REMOVED,
    "shipping_phone": "",
    "shipping_line1": REMOVED,
    "shipping_line2": "",
    "shipping_city": REMOVED,
    # shipping_district and shipping_province are kept: coarse, and used in delivery reports.
}


def anonymise_user(user):
    """Anonymise a customer account. Refused for staff accounts and while
    any order is still active, because that order still has to be delivered."""
    if user.is_staff or user.is_superuser or user.groups.exists():
        raise CannotAnonymise("Staff accounts cannot be deleted here. Ask the shop owner.")
    if Order.objects.filter(user=user, status__in=ACTIVE_STATUSES).exists():
        raise CannotAnonymise(
            "You have an order that is still being processed or delivered. "
            "You can delete your account once it is delivered or cancelled."
        )

    user_id = user.pk
    with transaction.atomic():
        Order.objects.filter(user=user).update(guest_email="", **SHIPPING_PLACEHOLDERS)
        Address.objects.filter(user=user).delete()
        ConsentRecord.objects.filter(user=user).update(guest_email="", session_key="")

        user.email = f"deleted-user-{user_id}@{ANONYMISED_DOMAIN}"
        user.full_name = ""
        user.is_active = False
        user.set_unusable_password()  # also ends every other signed-in session
        user.save()
        # The customer's own email is never written to the audit log.
        audit.record(
            actor=f"customer #{user_id}",
            action="privacy.account_anonymised",
            target_type="user",
            target_id=user_id,
        )
    # The cart, if any, is left: its held items expire and the existing
    # release_expired_reservations command returns their stock.


def anonymise_old_guest_data(retention_days, *, now=None, dry_run=False):
    """Anonymise guest orders (finished ones only) and guest consent records
    older than ``retention_days``. Returns (orders, consents) counts."""
    cutoff = (now or timezone.now()) - timedelta(days=retention_days)
    orders = Order.objects.filter(
        user__isnull=True, placed_at__lt=cutoff, status__in=FINISHED_STATUSES
    ).exclude(guest_email__endswith=f"@{ANONYMISED_DOMAIN}")
    consents = ConsentRecord.objects.filter(user__isnull=True, created_at__lt=cutoff).exclude(
        guest_email="", session_key=""
    )
    if dry_run:
        return orders.count(), consents.count()

    order_count = 0
    with transaction.atomic():
        # One update per order: guest_email must stay unique-looking and non-empty
        # (an order needs a user or a guest email), and marks the order as done.
        for pk in orders.values_list("pk", flat=True):
            Order.objects.filter(pk=pk).update(
                guest_email=f"guest-order-{pk}@{ANONYMISED_DOMAIN}", **SHIPPING_PLACEHOLDERS
            )
            order_count += 1
        consent_count = consents.update(guest_email="", session_key="")
    return order_count, consent_count
