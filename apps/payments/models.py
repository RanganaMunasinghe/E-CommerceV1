"""PayHere payments and the notifications that report them.

See docs/ARCHITECTURE.md, "PayHere". Receiving a notification and processing
it are separate steps: PaymentNotification is saved first, with the server's
own receipt time, and processed afterwards, so a slow or failed processing
step can never make an on-time notification look late.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel

MONEY_FIELD = {"max_digits": 12, "decimal_places": 2}


class Payment(TimeStampedModel):
    """One PayHere payment, identified by PayHere's payment_id.

    payment_id is not covered by PayHere's signature, so it identifies a
    record but is not proof on its own (see docs/ARCHITECTURE.md).
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SUCCESS = "SUCCESS", "Success"
        CANCELLED = "CANCELLED", "Cancelled"
        FAILED = "FAILED", "Failed"
        CHARGEBACK = "CHARGEBACK", "Charged back"

    class Source(models.TextChoices):
        NOTIFY = "NOTIFY", "Payment notification"
        RETRIEVAL = "RETRIEVAL", "Retrieval API lookup"

    class ReviewStatus(models.TextChoices):
        NOT_REQUIRED = "NOT_REQUIRED", "Not required"
        FLAGGED = "FLAGGED", "Flagged"
        RESOLVED = "RESOLVED", "Resolved"

    class ReviewReason(models.TextChoices):
        LATE = "LATE", "Payment first received after the deadline"
        RECEIVED_IN_TIME = "RECEIVED_IN_TIME", "Received in time, but the order had already expired"
        ORDER_CANCELLED = "ORDER_CANCELLED", "Payment for an order cancelled by the customer or staff"
        PAID_ORDER_CANCELLED = "PAID_ORDER_CANCELLED", "Paid order was cancelled"
        DUPLICATE = "DUPLICATE", "Additional payment for an order already paid"
        MISMATCH = "MISMATCH", "Wrong amount or currency"
        CHARGEBACK = "CHARGEBACK", "Chargeback"
        FOUND_BY_LOOKUP = "FOUND_BY_LOOKUP", "Found by the Retrieval API after expiry"

    class Decision(models.TextChoices):
        RESTORED = "RESTORED", "Order restored"
        REFUND_TO_ARRANGE = "REFUND_TO_ARRANGE", "Refund to be arranged by hand"
        NO_ACTION = "NO_ACTION", "No action needed"

    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, related_name="payments")
    payment_id = models.CharField(max_length=64, unique=True)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.NOTIFY)
    status = models.CharField(max_length=10, choices=Status.choices)
    amount = models.DecimalField(**MONEY_FIELD)
    currency = models.CharField(max_length=3)
    method = models.CharField(max_length=20, blank=True)
    # True only for the one payment that moved its order to PAID.
    confirmed_order = models.BooleanField(default=False)

    review_status = models.CharField(
        max_length=12, choices=ReviewStatus.choices, default=ReviewStatus.NOT_REQUIRED
    )
    review_reason = models.CharField(max_length=24, choices=ReviewReason.choices, blank=True)
    decision = models.CharField(max_length=20, choices=Decision.choices, blank=True)
    decision_note = models.TextField(blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["order"], condition=Q(confirmed_order=True), name="one_confirming_payment_per_order"
            ),
        ]

    def __str__(self):
        return f"{self.payment_id} ({self.status})"

    def flag(self, reason):
        """Mark for staff review. A case already resolved is reopened, since
        new evidence (for example a chargeback) needs a fresh look."""
        self.review_status = self.ReviewStatus.FLAGGED
        self.review_reason = reason


class PaymentNotification(models.Model):
    """One notification from PayHere, stored before it is processed.

    Unique on (payhere_payment_id, status_code): a repeat only increases
    delivery_count and keeps the first received_at.
    """

    class Outcome(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Order confirmed"
        FLAGGED = "FLAGGED", "Flagged for review"
        RECORDED = "RECORDED", "Recorded only"

    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, related_name="payment_notifications")
    payment = models.ForeignKey(
        Payment, null=True, blank=True, on_delete=models.PROTECT, related_name="notifications"
    )
    payhere_payment_id = models.CharField(max_length=64)
    status_code = models.SmallIntegerField()
    amount = models.DecimalField(**MONEY_FIELD)
    currency = models.CharField(max_length=3)
    method = models.CharField(max_length=20, blank=True)
    status_message = models.CharField(max_length=255, blank=True)
    received_at = models.DateTimeField(help_text="Server clock, taken first thing in the webhook request.")
    processed_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=10, choices=Outcome.choices, blank=True)
    processing_error = models.TextField(blank=True)
    delivery_count = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["received_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["payhere_payment_id", "status_code"], name="one_notification_per_payment_status"
            ),
        ]

    def __str__(self):
        return f"{self.payhere_payment_id} status {self.status_code}"


class PaymentLookup(models.Model):
    """The one Retrieval API lookup made for an expired order.

    Created before the lookup is attempted, so each expired order is looked
    up at most once; a failed or interrupted lookup is logged, not retried
    (see docs/ARCHITECTURE.md, "Webhook receipt and expiry").
    """

    class Outcome(models.TextChoices):
        STARTED = "STARTED", "Started"
        NOTHING_FOUND = "NOTHING_FOUND", "No successful payment found"
        FOUND = "FOUND", "Successful payment found and flagged"
        SKIPPED = "SKIPPED", "Skipped: Retrieval API not configured"
        FAILED = "FAILED", "Lookup failed"

    order = models.OneToOneField("orders.Order", on_delete=models.PROTECT, related_name="payment_lookup")
    created_at = models.DateTimeField(auto_now_add=True)
    outcome = models.CharField(max_length=14, choices=Outcome.choices, default=Outcome.STARTED)
    detail = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return f"Lookup for {self.order_id}: {self.outcome}"
