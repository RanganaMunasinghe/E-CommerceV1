"""The test database is built by running every migration on an empty
database, so these tests check what a fresh installation really gets."""

import pytest
from django.contrib.auth.models import Group


def _codenames(group_name):
    group = Group.objects.get(name=group_name)
    return {f"{p.content_type.app_label}.{p.codename}" for p in group.permissions.select_related("content_type")}


@pytest.mark.django_db
def test_shop_manager_gets_its_django_permissions_on_a_fresh_database():
    perms = _codenames("Shop Manager")
    assert {"catalog.change_product", "orders.change_order", "core.change_sitesettings", "cart.view_cart"} <= perms
    assert not any(p.startswith("accounts.") for p in perms)


@pytest.mark.django_db
def test_staff_gets_only_orders_and_stock_permissions_on_a_fresh_database():
    perms = _codenames("Staff")
    assert {"orders.change_order", "orders.view_stockmovement", "catalog.view_product"} <= perms
    assert {p.split(".")[0] for p in perms} == {"orders", "catalog"}
