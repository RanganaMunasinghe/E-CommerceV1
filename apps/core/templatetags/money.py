"""Money formatting for templates. Amounts are Decimal; never format them as float."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def money(amount, currency="LKR"):
    """Format 1200 as 'LKR 1,200.00'. Returns '' for an empty value."""
    if amount in (None, ""):
        return ""
    try:
        value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return ""
    return f"{currency} {value:,.2f}"
