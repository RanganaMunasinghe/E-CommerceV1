import pytest
from django.core import mail
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Product
from apps.catalog.tests.helpers import make_category, make_product
from apps.orders.models import Address, Order

CHECKOUT_FIELDS = {
    "full_name": "Nimal Perera",
    "phone": "0771234567",
    "line1": "12 Main Street",
    "line2": "",
    "city": "Kandy",
    "district": "Kandy",
    "payment_method": "COD",
    "accept_privacy": "on",
}


@pytest.fixture
def tea(db):
    return make_category("Tea", "tea")


@pytest.fixture
def product(tea):
    return make_product(tea, "green-tea", name="Green Tea", price="100.00", units=10)


@pytest.fixture
def buyer(db):
    return User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")


def add_to_cart(client, product, quantity=1):
    return client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": quantity}, content_type="application/json"
    )


# ---- checkout page ----

@pytest.mark.django_db
def test_checkout_redirects_to_cart_when_empty(client):
    response = client.get(reverse("checkout"))
    assert response.status_code == 302
    assert response.url == reverse("cart_page")


@pytest.mark.django_db
def test_viewing_the_checkout_page_creates_no_new_cart_order_or_address(client, product):
    add_to_cart(client, product, 1)  # a cart already exists from this
    carts_before = Cart.objects.count()

    response = client.get(reverse("checkout"))

    assert response.status_code == 200
    assert Cart.objects.count() == carts_before
    assert not Order.objects.exists()
    assert not Address.objects.exists()


@pytest.mark.django_db
def test_viewing_the_guest_lookup_page_creates_no_session_cart_or_order(client):
    response = client.get(reverse("guest_order_lookup"))
    assert response.status_code == 200
    assert "sessionid" not in response.cookies
    assert not Cart.objects.exists()
    assert not Order.objects.exists()


@pytest.mark.django_db
def test_guest_checkout_places_an_order_and_sends_a_confirmation_email(client, product, django_capture_on_commit_callbacks):
    add_to_cart(client, product, 2)
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(reverse("checkout"), dict(CHECKOUT_FIELDS, email="guest@example.com"))
    order = Order.objects.get()
    assert response.status_code == 302
    assert response.url == reverse("order_confirmation", args=[order.order_number])
    assert order.guest_email == "guest@example.com"
    assert len(mail.outbox) == 1
    assert order.order_number in mail.outbox[0].subject


@pytest.mark.django_db
def test_guest_checkout_requires_an_email(client, product):
    add_to_cart(client, product, 1)
    response = client.post(reverse("checkout"), CHECKOUT_FIELDS)
    assert response.status_code == 200  # form redisplayed with an error
    assert not Order.objects.exists()


@pytest.mark.django_db
def test_signed_in_checkout_places_an_order(client, buyer, product):
    client.force_login(buyer)
    add_to_cart(client, product, 1)
    response = client.post(reverse("checkout"), CHECKOUT_FIELDS)
    order = Order.objects.get()
    assert response.status_code == 302
    assert order.user_id == buyer.id


@pytest.mark.django_db
def test_signed_in_checkout_can_save_the_address(client, buyer, product):
    client.force_login(buyer)
    add_to_cart(client, product, 1)
    client.post(reverse("checkout"), dict(CHECKOUT_FIELDS, save_address="on"))
    assert Address.objects.filter(user=buyer).count() == 1


@pytest.mark.django_db
def test_checkout_with_an_already_cleaned_up_cart_shows_a_message_and_no_order(client, product):
    response = add_to_cart(client, product, 2)
    item_id = response.json()["items"][0]["id"]
    # Simulate release_expired_reservations having already cleaned up the
    # only item: nothing is left in the cart to check out.
    CartItem.objects.filter(pk=item_id).delete()

    response = client.post(reverse("checkout"), dict(CHECKOUT_FIELDS, email="guest@example.com"), follow=True)
    assert not Order.objects.exists()
    assert b"Your cart is empty" in response.content


@pytest.mark.django_db
def test_double_submitting_checkout_creates_only_one_order(client, product):
    add_to_cart(client, product, 1)
    first = client.post(reverse("checkout"), dict(CHECKOUT_FIELDS, email="guest@example.com"))
    second = client.post(reverse("checkout"), dict(CHECKOUT_FIELDS, email="guest@example.com"), follow=True)
    assert first.status_code == 302
    assert Order.objects.count() == 1
    assert b"Your cart is empty" in second.content


@pytest.mark.django_db
def test_confirmation_page_is_visible_right_after_placing_a_guest_order(client, product):
    add_to_cart(client, product, 1)
    post = client.post(reverse("checkout"), dict(CHECKOUT_FIELDS, email="guest@example.com"))
    response = client.get(post.url)
    assert response.status_code == 200
    assert b"Thank you for your order" in response.content


@pytest.mark.django_db
def test_confirmation_page_can_be_refreshed_by_the_same_session(client, product):
    add_to_cart(client, product, 1)
    post = client.post(reverse("checkout"), dict(CHECKOUT_FIELDS, email="guest@example.com"))
    first_view = client.get(post.url)
    second_view = client.get(post.url)  # a refresh, not a second checkout
    assert first_view.status_code == 200
    assert second_view.status_code == 200
    assert b"Thank you for your order" in second_view.content


@pytest.mark.django_db
def test_confirmation_page_is_never_shown_to_a_different_session(client, product):
    add_to_cart(client, product, 1)
    post = client.post(reverse("checkout"), dict(CHECKOUT_FIELDS, email="guest@example.com"))
    client.get(post.url)  # viewed once by the session that placed it

    stranger = Client()
    response = stranger.get(post.url)
    assert response.status_code == 404


# ---- order history, detail and cancel ----

@pytest.mark.django_db
def test_order_history_requires_login(client):
    response = client.get(reverse("order_history"))
    assert response.status_code == 302


@pytest.mark.django_db
def test_customer_cannot_view_another_customers_order_detail(client, buyer, product, django_user_model):
    client.force_login(buyer)
    add_to_cart(client, product, 1)
    order_number = Order.objects.create(
        order_number="ORD-TEST-0001", user=buyer, payment_method=Order.PaymentMethod.COD, currency="LKR",
        subtotal="10.00", total="10.00", shipping_full_name="A", shipping_phone="0770000000", shipping_line1="x",
        shipping_city="Kandy", shipping_district="Kandy", shipping_province="Central",
    ).order_number

    other = django_user_model.objects.create_user(email="other@example.com", password="a-strong-pass-123")
    other_client = Client()
    other_client.force_login(other)
    response = other_client.get(reverse("order_detail", args=[order_number]))
    assert response.status_code == 404


@pytest.mark.django_db
def test_customer_can_cancel_a_pending_order(client, buyer, product):
    client.force_login(buyer)
    add_to_cart(client, product, 2)
    post = client.post(reverse("checkout"), CHECKOUT_FIELDS)
    order = Order.objects.get()

    response = client.post(reverse("cancel_order", args=[order.order_number]))
    order.refresh_from_db()
    assert response.status_code == 302
    assert order.status == Order.Status.CANCELLED
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_cancel_a_non_pending_order_shows_an_error_and_changes_nothing(client, buyer, product):
    client.force_login(buyer)
    add_to_cart(client, product, 1)
    client.post(reverse("checkout"), CHECKOUT_FIELDS)
    order = Order.objects.get()
    order.status = Order.Status.PROCESSING
    order.save(update_fields=["status"])

    response = client.post(reverse("cancel_order", args=[order.order_number]), follow=True)
    order.refresh_from_db()
    assert order.status == Order.Status.PROCESSING
    assert b"can no longer be cancelled" in response.content


# ---- guest order lookup ----

@pytest.mark.django_db
def test_guest_order_lookup_needs_both_order_number_and_email(client, product):
    add_to_cart(client, product, 1)
    client.post(reverse("checkout"), dict(CHECKOUT_FIELDS, email="guest@example.com"))
    order = Order.objects.get()

    # The submitted order number is naturally echoed back into the form
    # field, so the absence check is on the result section, not that string.
    wrong_email = Client().get(
        reverse("guest_order_lookup"), {"order_number": order.order_number, "email": "nope@example.com"}
    )
    assert b"No matching order was found" in wrong_email.content
    assert b"Status:" not in wrong_email.content

    right = Client().get(reverse("guest_order_lookup"), {"order_number": order.order_number, "email": "guest@example.com"})
    assert b"Status:" in right.content
    assert order.order_number.encode() in right.content
    assert b"Shipping address" in right.content
    assert b"12 Main Street" in right.content


# ---- saved addresses ----

@pytest.mark.django_db
def test_customer_can_add_edit_and_delete_an_address(client, buyer):
    client.force_login(buyer)
    client.post(reverse("address_create"), {
        "full_name": "Nimal Perera", "phone": "0771234567", "line1": "12 Main Street",
        "line2": "", "city": "Kandy", "district": "Kandy",
    })
    address = Address.objects.get(user=buyer)

    client.post(reverse("address_edit", args=[address.pk]), {
        "full_name": "Nimal Perera", "phone": "0771234567", "line1": "99 New Road",
        "line2": "", "city": "Galle", "district": "Galle",
    })
    address.refresh_from_db()
    assert address.city == "Galle"
    assert address.province == "Southern"

    client.post(reverse("address_delete", args=[address.pk]))
    assert not Address.objects.filter(pk=address.pk).exists()


@pytest.mark.django_db
def test_a_customer_cannot_edit_or_delete_another_customers_address(client, buyer, django_user_model):
    other = django_user_model.objects.create_user(email="other@example.com", password="a-strong-pass-123")
    address = Address.objects.create(
        user=other, full_name="Other", phone="0770000000", line1="1 Road", city="Kandy", district="Kandy"
    )
    client.force_login(buyer)
    response = client.post(reverse("address_delete", args=[address.pk]))
    assert response.status_code == 404
    assert Address.objects.filter(pk=address.pk).exists()
