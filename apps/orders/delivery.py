"""Delivery fee by district, with an optional free-delivery threshold.

The fee is worked out on the server at checkout and copied onto the order,
so a later change to a zone's fee never changes an existing order.
"""

from decimal import Decimal

from apps.core.models import SiteSettings
from apps.orders.models import DeliveryZone


class DeliveryUnavailable(Exception):
    """The shop does not deliver to this district."""

    def __init__(self, district):
        self.district = district
        super().__init__(f"Delivery to {district} is not available.")


def free_delivery_threshold():
    return SiteSettings.load().free_delivery_threshold


def delivery_fee(district, subtotal):
    """Fee for delivering an order with this subtotal to this district.

    Free when a threshold is set and the subtotal reaches it (">=", so an
    order of exactly the threshold is free).
    """
    zone = DeliveryZone.objects.filter(district=district, is_active=True).first()
    if zone is None:
        raise DeliveryUnavailable(district)
    threshold = free_delivery_threshold()
    if threshold is not None and subtotal >= threshold:
        return Decimal("0.00")
    return zone.fee


def fee_table():
    """{district: fee as a 2-decimal string} for active zones, for the checkout page's live estimate."""
    return {zone.district: f"{zone.fee:.2f}" for zone in DeliveryZone.objects.filter(is_active=True)}
