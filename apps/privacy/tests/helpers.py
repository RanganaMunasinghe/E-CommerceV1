from datetime import timedelta
from decimal import Decimal
from itertools import count

from django.utils import timezone

from apps.catalog.models import Category
from apps.catalog.tests.helpers import make_product
from apps.orders.models import Order, OrderItem

_numbers = count(1)


def make_order(*, user=None, guest_email="", status=Order.Status.DELIVERED, days_ago=0, product=None):
    """An order written straight to the database, for privacy tests that only read or anonymise it."""
    if product is None:
        category, _ = Category.objects.get_or_create(slug="tea", defaults={"name": "Tea"})
        product = make_product(category, f"tea-{next(_numbers)}", price="100.00", units=10)
    order = Order.objects.create(
        order_number=f"T{next(_numbers):06d}",
        user=user,
        guest_email=guest_email,
        status=status,
        payment_method=Order.PaymentMethod.COD,
        stock_status=Order.StockStatus.RELEASED if status == Order.Status.CANCELLED else Order.StockStatus.COMMITTED,
        placed_at=timezone.now() - timedelta(days=days_ago),
        currency="LKR",
        subtotal=Decimal("200.00"),
        delivery_fee=Decimal("350.00"),
        total=Decimal("550.00"),
        shipping_full_name="Nimal Perera",
        shipping_phone="0771234567",
        shipping_line1="12 Main Street",
        shipping_line2="Off Temple Road",
        shipping_city="Kandy",
        shipping_district="Kandy",
        shipping_province="Central",
    )
    OrderItem.objects.create(order=order, product=product, product_name="Green Tea", unit_price=Decimal("100.00"), quantity=2)
    return order
