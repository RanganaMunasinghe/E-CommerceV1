"""Cart models. Reservation rules are added in Phase 3; Phase 1 defines the data only."""

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel


class Cart(TimeStampedModel):
    """A signed-in customer has one cart. A guest cart is found by its Django session key."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="cart",
    )
    session_key = models.CharField(max_length=40, null=True, blank=True, unique=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(user__isnull=False) | Q(session_key__isnull=False),
                name="cart_has_an_owner",
            ),
        ]

    def __str__(self):
        return f"Cart {self.pk}"


class CartItem(TimeStampedModel):
    class HoldStatus(models.TextChoices):
        HELD = "HELD", "Held"
        RELEASED = "RELEASED", "Released"
        TRANSFERRED = "TRANSFERRED", "Transferred to an order"

    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="cart_items")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    hold_status = models.CharField(max_length=12, choices=HoldStatus.choices, default=HoldStatus.HELD)
    expires_at = models.DateTimeField(null=True, blank=True, help_text="When this reservation ends.")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["cart", "product"], name="one_cart_item_per_product"),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="cart_item_quantity_positive"),
        ]

    def __str__(self):
        return f"{self.quantity} x product {self.product_id}"
