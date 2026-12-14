from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.catalog.models import Category, Product


@pytest.mark.django_db
def test_sku_is_unique():
    tea = Category.objects.create(name="Tea", slug="tea")
    Product.objects.create(category=tea, name="A", slug="a", sku="SKU-1", price=Decimal("1.00"))
    with pytest.raises(IntegrityError), transaction.atomic():
        Product.objects.create(category=tea, name="B", slug="b", sku="SKU-1", price=Decimal("2.00"))


@pytest.mark.django_db
def test_category_can_have_a_parent_but_not_itself():
    tea = Category.objects.create(name="Tea", slug="tea")
    green = Category.objects.create(name="Green tea", slug="green-tea", parent=tea)
    assert list(tea.children.all()) == [green]
    tea.parent = tea
    with pytest.raises(ValidationError):
        tea.full_clean()


@pytest.mark.django_db
def test_top_level_category_has_no_parent():
    assert Category.objects.create(name="Spices", slug="spices").parent is None
