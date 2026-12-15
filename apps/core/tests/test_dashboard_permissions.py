"""Permission matrix for /manage/ (see docs/ARCHITECTURE.md, "Staff
dashboard and roles"): Shop Manager has everything; Staff has orders and
stock only; everyone else is refused.
"""

import pytest
from django.contrib.auth.models import Group
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.roles import SHOP_MANAGER, STAFF
from apps.catalog.tests.helpers import make_category, make_product


@pytest.fixture
def shop_manager(db):
    user = User.objects.create_user(email="manager@example.com", password="a-strong-pass-123", is_staff=True)
    user.groups.add(Group.objects.get(name=SHOP_MANAGER))
    return user


@pytest.fixture
def staff_user(db):
    user = User.objects.create_user(email="staff@example.com", password="a-strong-pass-123", is_staff=True)
    user.groups.add(Group.objects.get(name=STAFF))
    return user


@pytest.fixture
def customer(db):
    return User.objects.create_user(email="buyer@example.com", password="a-strong-pass-123")


@pytest.fixture
def product(db):
    tea = make_category("Tea", "tea")
    return make_product(tea, "green-tea", units=5)


def logged_in(user):
    client = Client()
    client.force_login(user)
    return client


MANAGER_ONLY_URLS = [
    lambda: reverse("dashboard_category_list"),
    lambda: reverse("dashboard_category_create"),
    lambda: reverse("dashboard_customer_list"),
    lambda: reverse("dashboard_apikey_list"),
    lambda: reverse("dashboard_apikey_create"),
    lambda: reverse("dashboard_product_create"),
]

STAFF_AND_MANAGER_URLS = [
    lambda: reverse("dashboard_home"),
    lambda: reverse("dashboard_order_list"),
    lambda: reverse("dashboard_product_list"),
]


@pytest.mark.django_db
def test_groups_exist_from_the_data_migration():
    assert Group.objects.filter(name=SHOP_MANAGER).exists()
    assert Group.objects.filter(name=STAFF).exists()


@pytest.mark.parametrize("url_factory", MANAGER_ONLY_URLS)
@pytest.mark.django_db
def test_shop_manager_can_reach_manager_only_pages(shop_manager, url_factory):
    response = logged_in(shop_manager).get(url_factory())
    assert response.status_code == 200


@pytest.mark.parametrize("url_factory", MANAGER_ONLY_URLS)
@pytest.mark.django_db
def test_staff_cannot_reach_manager_only_pages(staff_user, url_factory):
    response = logged_in(staff_user).get(url_factory())
    assert response.status_code == 403


@pytest.mark.parametrize("url_factory", MANAGER_ONLY_URLS)
@pytest.mark.django_db
def test_customer_cannot_reach_manager_only_pages(customer, url_factory):
    response = logged_in(customer).get(url_factory())
    assert response.status_code == 403


@pytest.mark.parametrize("url_factory", MANAGER_ONLY_URLS)
@pytest.mark.django_db
def test_anonymous_is_redirected_to_login_for_manager_only_pages(url_factory):
    response = Client().get(url_factory())
    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))


@pytest.mark.parametrize("url_factory", STAFF_AND_MANAGER_URLS)
@pytest.mark.django_db
def test_shop_manager_can_reach_shared_pages(shop_manager, url_factory):
    assert logged_in(shop_manager).get(url_factory()).status_code == 200


@pytest.mark.parametrize("url_factory", STAFF_AND_MANAGER_URLS)
@pytest.mark.django_db
def test_staff_can_reach_shared_pages(staff_user, url_factory):
    assert logged_in(staff_user).get(url_factory()).status_code == 200


@pytest.mark.parametrize("url_factory", STAFF_AND_MANAGER_URLS)
@pytest.mark.django_db
def test_customer_cannot_reach_shared_dashboard_pages(customer, url_factory):
    assert logged_in(customer).get(url_factory()).status_code == 403


@pytest.mark.django_db
def test_staff_can_view_but_not_edit_a_product(staff_user, product):
    client = logged_in(staff_user)
    detail = client.get(reverse("dashboard_product_detail", args=[product.slug]))
    assert detail.status_code == 200

    edit = client.get(reverse("dashboard_product_edit", args=[product.slug]))
    assert edit.status_code == 403


@pytest.mark.django_db
def test_shop_manager_can_view_and_edit_a_product(shop_manager, product):
    client = logged_in(shop_manager)
    edit = client.get(reverse("dashboard_product_edit", args=[product.slug]))
    assert edit.status_code == 200


@pytest.mark.django_db
def test_staff_can_adjust_stock(staff_user, product):
    client = logged_in(staff_user)
    response = client.post(
        reverse("dashboard_product_detail", args=[product.slug]),
        {"action": "adjust_stock", "delta": "3", "reason": "Stocktake"},
    )
    assert response.status_code == 302
    product.refresh_from_db()
    assert product.stock == 8
