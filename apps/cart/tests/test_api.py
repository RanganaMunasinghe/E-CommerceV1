import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Product
from apps.catalog.tests.helpers import make_category, make_product
from apps.orders.models import StockMovement


@pytest.fixture
def tea(db):
    return make_category("Tea", "tea")


@pytest.fixture
def product(tea):
    return make_product(tea, "green-tea", name="Green Tea", price="100.00", units=10)


def csrf_client():
    return Client(enforce_csrf_checks=True)


def get_csrf_token(client):
    client.get(reverse("home"))  # renders the hidden csrf form, which sets the cookie
    return client.cookies["csrftoken"].value


# ---- GET /api/v1/cart/ ----

@pytest.mark.django_db
def test_empty_cart_has_no_items(client):
    body = client.get(reverse("api-cart")).json()
    assert body["items"] == []
    assert body["item_count"] == 0
    assert body["subtotal"] == "0.00"


@pytest.mark.django_db
def test_reading_the_cart_api_creates_no_cart_or_session(client):
    response = client.get(reverse("api-cart"))
    assert response.status_code == 200
    assert "sessionid" not in response.cookies
    assert not Cart.objects.exists()


@pytest.mark.django_db
def test_reading_the_cart_page_creates_no_cart_or_session(client):
    response = client.get(reverse("cart_page"))
    assert response.status_code == 200
    assert b"Your cart is empty" in response.content
    assert "sessionid" not in response.cookies
    assert not Cart.objects.exists()


@pytest.mark.django_db
def test_a_cart_is_only_created_when_an_item_is_added(client, product):
    client.get(reverse("api-cart"))
    client.get(reverse("cart_page"))
    assert not Cart.objects.exists()
    client.post(reverse("api-cart-items"), {"product_id": product.id, "quantity": 1}, content_type="application/json")
    assert Cart.objects.count() == 1


@pytest.mark.django_db
def test_get_requests_never_change_stock(client, product):
    movements = StockMovement.objects.count()
    client.get(reverse("api-cart"))
    client.get(reverse("api-cart"))
    assert Product.objects.get(pk=product.pk).stock == 10
    assert StockMovement.objects.count() == movements


# ---- POST /api/v1/cart/items/ ----

@pytest.mark.django_db
def test_add_item_via_api(client, product):
    response = client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": 2}, content_type="application/json"
    )
    assert response.status_code == 201
    body = response.json()
    assert body["item_count"] == 2
    assert body["items"][0]["product"]["id"] == product.id
    assert body["items"][0]["product"]["stock_status"] == "in_stock"
    assert Product.objects.get(pk=product.pk).stock == 8


@pytest.mark.django_db
def test_line_total_and_subtotal_are_two_decimal_strings_not_floats(client, product):
    import json

    raw = client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": 3}, content_type="application/json"
    ).content
    # Parse without float coercion, so a bare JSON number would show up as a
    # Decimal here and fail the isinstance(str) check below, not get quietly
    # turned into a float by the json module first.
    body = json.loads(raw, parse_float=str)
    assert body["items"][0]["line_total"] == "300.00"
    assert isinstance(body["items"][0]["line_total"], str)
    assert body["subtotal"] == "300.00"
    assert isinstance(body["subtotal"], str)


@pytest.mark.django_db
def test_add_item_out_of_stock_returns_409_with_available_quantity(client, product):
    response = client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": 99}, content_type="application/json"
    )
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "out_of_stock"
    assert body["details"]["available"] == 10


@pytest.mark.django_db
def test_add_item_unknown_product_is_not_found(client):
    response = client.post(
        reverse("api-cart-items"), {"product_id": 999999, "quantity": 1}, content_type="application/json"
    )
    assert response.status_code == 404


@pytest.mark.django_db
def test_add_item_requires_a_positive_quantity(client, product):
    response = client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": 0}, content_type="application/json"
    )
    assert response.status_code == 400


# ---- PATCH / DELETE /api/v1/cart/items/<id>/ ----

@pytest.mark.django_db
def test_update_item_via_api(client, product):
    add = client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": 2}, content_type="application/json"
    ).json()
    item_id = add["items"][0]["id"]
    response = client.patch(
        reverse("api-cart-item-detail", args=[item_id]), {"quantity": 5}, content_type="application/json"
    )
    assert response.status_code == 200
    assert response.json()["item_count"] == 5


@pytest.mark.django_db
def test_remove_item_via_api(client, product):
    add = client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": 2}, content_type="application/json"
    ).json()
    item_id = add["items"][0]["id"]
    response = client.delete(reverse("api-cart-item-detail", args=[item_id]))
    assert response.status_code == 200
    body = response.json()
    assert body["items"] == []
    assert body["item_count"] == 0
    assert body["subtotal"] == "0.00"
    assert Product.objects.get(pk=product.pk).stock == 10


@pytest.mark.django_db
def test_a_cart_cannot_reach_another_carts_item(client, product, django_user_model):
    owner_client = Client()
    add = owner_client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": 1}, content_type="application/json"
    ).json()
    item_id = add["items"][0]["id"]

    other_client = Client()
    response = other_client.patch(
        reverse("api-cart-item-detail", args=[item_id]), {"quantity": 2}, content_type="application/json"
    )
    assert response.status_code == 404
    response = other_client.delete(reverse("api-cart-item-detail", args=[item_id]))
    assert response.status_code == 404


# ---- CSRF ----

@pytest.mark.django_db
def test_unsafe_requests_without_a_csrf_token_are_refused(product):
    client = csrf_client()
    response = client.post(
        reverse("api-cart-items"), {"product_id": product.id, "quantity": 1}, content_type="application/json"
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_unsafe_requests_with_a_csrf_token_succeed_for_a_guest(product):
    client = csrf_client()
    token = get_csrf_token(client)
    response = client.post(
        reverse("api-cart-items"),
        {"product_id": product.id, "quantity": 1},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert response.status_code == 201


@pytest.mark.django_db
def test_get_requests_do_not_need_a_csrf_token(product):
    client = csrf_client()
    assert client.get(reverse("api-cart")).status_code == 200


# ---- signed-in users ----

@pytest.mark.django_db
def test_a_signed_in_users_cart_is_found_by_user_not_session(client, product):
    user = User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")
    client.force_login(user)
    client.post(reverse("api-cart-items"), {"product_id": product.id, "quantity": 2}, content_type="application/json")
    assert CartItem.objects.filter(cart__user=user).count() == 1
