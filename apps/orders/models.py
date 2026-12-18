"""Order-side models: addresses, orders, order items and stock movements.

StockMovement lives here, not in catalog. The stock service writes these
records, so catalog never has to import orders at model level.
"""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.models import TimeStampedModel
from apps.orders.constants import DISTRICT_CHOICES, DISTRICT_TO_PROVINCE, PROVINCE_CHOICES

PHONE_VALIDATOR = RegexValidator(r"^\+?[0-9 ()-]{7,20}$", "Enter a valid phone number.")
MONEY_FIELD = {"max_digits": 12, "decimal_places": 2}
NON_NEGATIVE = [MinValueValidator(Decimal("0"))]


class Address(TimeStampedModel):
    """A saved delivery address belonging to a registered customer."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="addresses")
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, validators=[PHONE_VALIDATOR])
    line1 = models.CharField(max_length=200)
    line2 = models.CharField(max_length=200, blank=True)
    city = models.CharField(max_length=100)
    district = models.CharField(max_length=30, choices=DISTRICT_CHOICES)
    province = models.CharField(max_length=30, choices=PROVINCE_CHOICES, editable=False)
    is_default = models.BooleanField(
        default=False, help_text="Used first at checkout. Only one address per customer may be default."
    )

    class Meta:
        verbose_name_plural = "addresses"

    def __str__(self):
        return f"{self.full_name}, {self.city}, {self.district}"

    def save(self, *args, **kwargs):
        # The province always follows the district, so the two cannot disagree.
        if self.district in DISTRICT_TO_PROVINCE:
            self.province = DISTRICT_TO_PROVINCE[self.district]
        super().save(*args, **kwargs)


class Order(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PROCESSING = "PROCESSING", "Processing"
        SHIPPED = "SHIPPED", "Shipped"
        DELIVERED = "DELIVERED", "Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    class PaymentMethod(models.TextChoices):
        COD = "COD", "Cash on delivery"
        PAYHERE = "PAYHERE", "PayHere"

    class PaymentStatus(models.TextChoices):
        UNPAID = "UNPAID", "Unpaid"
        PAID = "PAID", "Paid"
        CHARGED_BACK = "CHARGED_BACK", "Charged back"

    class StockStatus(models.TextChoices):
        HELD = "HELD", "Held"
        COMMITTED = "COMMITTED", "Committed"
        RELEASED = "RELEASED", "Released"

    class CancelReason(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Customer"
        STAFF = "STAFF", "Staff"
        PAYMENT_EXPIRED = "PAYMENT_EXPIRED", "Payment expired"

    order_number = models.CharField(max_length=20, unique=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    guest_email = models.EmailField(blank=True)

    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    payment_method = models.CharField(max_length=10, choices=PaymentMethod.choices)
    payment_status = models.CharField(max_length=14, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID)
    stock_status = models.CharField(max_length=10, choices=StockStatus.choices, default=StockStatus.HELD)
    cancel_reason = models.CharField(max_length=20, choices=CancelReason.choices, blank=True)

    placed_at = models.DateTimeField(default=timezone.now)
    payment_due_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="PayHere orders only: placed_at plus 30 minutes. Never refreshed.",
    )

    currency = models.CharField(max_length=3)
    subtotal = models.DecimalField(**MONEY_FIELD, validators=NON_NEGATIVE)
    delivery_fee = models.DecimalField(**MONEY_FIELD, default=Decimal("0"), validators=NON_NEGATIVE)
    total = models.DecimalField(**MONEY_FIELD, validators=NON_NEGATIVE)

    # A copy of the shipping address, taken at checkout. Later edits to the
    # customer's saved address never change an existing order.
    shipping_full_name = models.CharField(max_length=150)
    shipping_phone = models.CharField(max_length=20)
    shipping_line1 = models.CharField(max_length=200)
    shipping_line2 = models.CharField(max_length=200, blank=True)
    shipping_city = models.CharField(max_length=100)
    shipping_district = models.CharField(max_length=30, choices=DISTRICT_CHOICES)
    shipping_province = models.CharField(max_length=30, choices=PROVINCE_CHOICES)

    class Meta:
        ordering = ["-placed_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(user__isnull=False) | ~Q(guest_email=""),
                name="order_has_a_customer",
            ),
        ]

    def __str__(self):
        return self.order_number


class OrderItem(models.Model):
    """One product line in an order. Copies the name and price, so later edits do not change the order."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="order_items")
    product_name = models.CharField(max_length=200)
    unit_price = models.DecimalField(**MONEY_FIELD, validators=NON_NEGATIVE)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=1), name="order_item_quantity_positive"),
        ]

    def __str__(self):
        return f"{self.quantity} x {self.product_name}"

    @property
    def line_total(self):
        return self.unit_price * self.quantity


class DeliveryZone(TimeStampedModel):
    """The delivery fee for one district. All 25 districts are created by a
    data migration; an inactive zone means the shop does not deliver there.
    Lives in orders, not payments, because checkout needs it and orders may
    not import payments (see docs/ARCHITECTURE.md, "Model ownership")."""

    district = models.CharField(max_length=30, choices=DISTRICT_CHOICES, unique=True)
    fee = models.DecimalField(**MONEY_FIELD, validators=NON_NEGATIVE, help_text="In the shop currency.")
    is_active = models.BooleanField(default=True, help_text="Untick to stop delivering to this district.")

    class Meta:
        ordering = ["district"]
        constraints = [
            models.CheckConstraint(condition=Q(fee__gte=0), name="delivery_fee_not_negative"),
        ]

    def __str__(self):
        return f"{self.district}: {self.fee}"


class StockMovement(models.Model):
    """One change to a product's available stock. Append-only.

    Written only by apps/catalog/stock.py, in the same transaction as the change.
    """

    class Reason(models.TextChoices):
        INITIAL = "INITIAL", "Initial stock"
        RESERVE = "RESERVE", "Reserved"
        RELEASE = "RELEASE", "Released"
        ADJUSTMENT = "ADJUSTMENT", "Manual adjustment"

    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="stock_movements")
    change = models.IntegerField(help_text="Units added (positive) or taken (negative).")
    reason = models.CharField(max_length=10, choices=Reason.choices)
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # One starting-stock record per product, enforced by the database.
            models.UniqueConstraint(
                fields=["product"],
                condition=Q(reason="INITIAL"),
                name="one_initial_stock_per_product",
            ),
        ]

    def __str__(self):
        return f"{self.product} {self.change:+d} ({self.reason})"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("Stock movements are append-only and cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Stock movements cannot be deleted.")
