from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.cart import services as cart_services
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Product
from apps.catalog.tests.helpers import make_category, make_product
from apps.orders import services
from apps.orders.models import Order, OrderItem, StockMovement

ADDRESS = {
    "full_name": "Nimal Perera",
    "phone": "0771234567",
    "line1": "12 Main Street",
    "line2": "",
    "city": "Kandy",
    "district": "Kandy",
}


@pytest.fixture
def tea(db):
    return make_category("Tea", "tea")


@pytest.fixture
def product(tea):
    return make_product(tea, "green-tea", name="Green Tea", price="100.00", units=10)


@pytest.fixture
def customer(db):
    return User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")


@pytest.fixture
def cart(db):
    return Cart.objects.create(session_key="guest-session")


# ---- place_order: happy paths ----

@pytest.mark.django_db
def test_guest_checkout_creates_an_order_and_empties_the_cart(cart, product):
    cart_services.add_item(cart, product.id, 2)
    order = services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")

    assert order.user is None
    assert order.guest_email == "guest@example.com"
    assert order.status == Order.Status.PENDING
    assert order.payment_method == Order.PaymentMethod.COD
    assert order.stock_status == Order.StockStatus.COMMITTED
    assert order.subtotal == Decimal("200.00")
    assert order.total == Decimal("200.00")
    assert order.shipping_district == "Kandy"
    assert order.shipping_province == "Central"
    assert OrderItem.objects.filter(order=order).count() == 1
    item = OrderItem.objects.get(order=order)
    assert item.product_name == "Green Tea"
    assert item.unit_price == Decimal("100.00")
    assert item.quantity == 2
    assert not cart.items.exists()
    # Stock was already reserved at add-to-cart time; checkout must not deduct again.
    assert Product.objects.get(pk=product.pk).stock == 8


@pytest.mark.django_db
def test_registered_user_checkout_links_the_order_to_the_user(cart, product, customer):
    cart_services.add_item(cart, product.id, 1)
    order = services.place_order(cart, address=ADDRESS, user=customer)
    assert order.user_id == customer.id
    assert order.guest_email == ""


@pytest.mark.django_db
def test_order_number_follows_the_daily_sequence(cart, tea, customer):
    product_a = make_product(tea, "a", units=5)
    product_b = make_product(tea, "b", units=5)
    cart_services.add_item(cart, product_a.id, 1)
    order1 = services.place_order(cart, address=ADDRESS, user=customer)

    cart2 = Cart.objects.create(session_key="guest-2")
    cart_services.add_item(cart2, product_b.id, 1)
    order2 = services.place_order(cart2, address=ADDRESS, guest_email="g@example.com")

    today = timezone.now()
    assert order1.order_number == f"ORD-{today:%Y%m%d}-0001"
    assert order2.order_number == f"ORD-{today:%Y%m%d}-0002"


@pytest.mark.django_db
def test_order_keeps_its_own_copy_of_the_shipping_address(cart, product, customer):
    from apps.orders.models import Address

    address = Address.objects.create(user=customer, **ADDRESS)
    cart_services.add_item(cart, product.id, 1)
    order = services.place_order(cart, address=ADDRESS, user=customer)

    address.city = "Galle"
    address.district = "Galle"
    address.save()

    order.refresh_from_db()
    assert order.shipping_city == "Kandy"
    assert order.shipping_district == "Kandy"


# ---- place_order: abort paths ----

@pytest.mark.django_db
def test_checkout_with_an_empty_cart_raises_and_creates_no_order(cart):
    with pytest.raises(services.EmptyCart):
        services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")
    assert not Order.objects.exists()


@pytest.mark.django_db
def test_checkout_with_an_expired_but_uncleaned_item_reserves_again_and_succeeds(cart, product):
    item = cart_services.add_item(cart, product.id, 3)
    CartItem.objects.filter(pk=item.pk).update(expires_at=timezone.now() - timedelta(minutes=1))

    order = services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")
    assert OrderItem.objects.get(order=order).quantity == 3
    assert Product.objects.get(pk=product.pk).stock == 7


@pytest.mark.django_db
def test_checking_out_twice_creates_only_one_order(cart, product):
    cart_services.add_item(cart, product.id, 2)
    services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")
    with pytest.raises(services.EmptyCart):
        services.place_order(cart, address=ADDRESS, guest_email="guest@example.com")
    assert Order.objects.count() == 1


# ---- cancel_order ----

@pytest.mark.django_db
def test_cancelling_a_pending_order_releases_stock_once(cart, product, customer):
    cart_services.add_item(cart, product.id, 3)  # stock now 7
    order = services.place_order(cart, address=ADDRESS, user=customer)

    cancelled = services.cancel_order(order)
    assert cancelled.status == Order.Status.CANCELLED
    assert cancelled.stock_status == Order.StockStatus.RELEASED
    assert cancelled.cancel_reason == Order.CancelReason.CUSTOMER
    assert Product.objects.get(pk=product.pk).stock == 10
    movements = StockMovement.objects.filter(product=product, reason=StockMovement.Reason.RELEASE, note="order_cancelled")
    assert movements.count() == 1


@pytest.mark.django_db
def test_cancelling_twice_releases_stock_only_once(cart, product, customer):
    cart_services.add_item(cart, product.id, 3)
    order = services.place_order(cart, address=ADDRESS, user=customer)
    services.cancel_order(order)
    with pytest.raises(services.CannotCancel):
        services.cancel_order(order)
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_cancelling_a_non_pending_order_is_refused(cart, product, customer):
    cart_services.add_item(cart, product.id, 1)
    order = services.place_order(cart, address=ADDRESS, user=customer)
    order.status = Order.Status.PROCESSING
    order.save(update_fields=["status"])
    with pytest.raises(services.CannotCancel):
        services.cancel_order(order)
    assert Product.objects.get(pk=product.pk).stock == 9
