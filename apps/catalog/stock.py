"""The only code that changes product stock.

Every function here changes stock with one atomic F() update and writes a
StockMovement in the same transaction. Nothing reads a stock number in Python,
adds to it and saves it back, because two requests could then overwrite each
other.

Imports run one way: this module imports the models; no models.py imports
this module, so there is no circular import.
"""

from django.db import IntegrityError, transaction
from django.db.models import F

from apps.catalog.models import Product
from apps.orders.models import StockMovement


class InsufficientStock(Exception):
    """Not enough available units for the requested reservation."""


class StockAlreadySet(Exception):
    """Initial stock was already recorded for this product."""


class InvalidQuantity(ValueError):
    """The quantity is not an acceptable whole number for this operation."""


def _whole_number(value, *, allow_zero):
    # bool is a subclass of int in Python, so exclude it explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidQuantity("Quantity must be a whole number.")
    if value < 0 or (value == 0 and not allow_zero):
        raise InvalidQuantity("Quantity must be positive." if not allow_zero else "Quantity cannot be negative.")
    return value


def set_initial_stock(product, quantity, *, user=None):
    """Record the starting stock for a new product. Allowed once per product."""
    quantity = _whole_number(quantity, allow_zero=True)
    try:
        with transaction.atomic():
            # The database allows one INITIAL movement per product, so a second
            # call fails here and nothing is changed.
            StockMovement.objects.create(
                product_id=product.pk,
                change=quantity,
                reason=StockMovement.Reason.INITIAL,
                created_by=user,
            )
            updated = Product.objects.filter(pk=product.pk).update(stock=F("stock") + quantity)
            if updated == 0:
                raise Product.DoesNotExist("Product not found.")
    except IntegrityError as exc:
        raise StockAlreadySet("This product already has its initial stock.") from exc
    product.refresh_from_db(fields=["stock"])


def reserve(product, quantity, *, user=None, note=""):
    """Take units out of available stock. Never goes below zero."""
    quantity = _whole_number(quantity, allow_zero=False)
    with transaction.atomic():
        updated = (
            Product.objects.filter(pk=product.pk, stock__gte=quantity)
            .update(stock=F("stock") - quantity)
        )
        if updated == 0:
            if not Product.objects.filter(pk=product.pk).exists():
                raise Product.DoesNotExist("Product not found.")
            raise InsufficientStock(f"Not enough stock for {quantity} unit(s).")
        StockMovement.objects.create(
            product_id=product.pk,
            change=-quantity,
            reason=StockMovement.Reason.RESERVE,
            note=note,
            created_by=user,
        )
    product.refresh_from_db(fields=["stock"])


def release(product, quantity, *, user=None, note=""):
    """Put units back into available stock."""
    quantity = _whole_number(quantity, allow_zero=False)
    with transaction.atomic():
        updated = Product.objects.filter(pk=product.pk).update(stock=F("stock") + quantity)
        if updated == 0:
            raise Product.DoesNotExist("Product not found.")
        StockMovement.objects.create(
            product_id=product.pk,
            change=quantity,
            reason=StockMovement.Reason.RELEASE,
            note=note,
            created_by=user,
        )
    product.refresh_from_db(fields=["stock"])
