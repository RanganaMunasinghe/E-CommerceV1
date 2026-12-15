from decimal import Decimal
from unittest import mock

import pytest

from apps.catalog import stock
from apps.catalog.models import Category, Product
from apps.orders.models import StockMovement


@pytest.fixture
def product(db):
    category = Category.objects.create(name="Tea", slug="tea")
    return Product.objects.create(
        category=category,
        name="Black Tea",
        slug="black-tea",
        sku="TEA-BLK",
        price=Decimal("650.00"),
    )


def current_stock(product):
    return Product.objects.get(pk=product.pk).stock


@pytest.mark.django_db
def test_initial_stock_sets_quantity_and_records_one_movement(product):
    stock.set_initial_stock(product, 10)
    assert product.stock == 10
    movement = StockMovement.objects.get(product=product)
    assert movement.reason == StockMovement.Reason.INITIAL
    assert movement.change == 10


@pytest.mark.django_db
def test_initial_stock_can_be_set_only_once(product):
    stock.set_initial_stock(product, 10)
    with pytest.raises(stock.StockAlreadySet):
        stock.set_initial_stock(product, 5)
    assert current_stock(product) == 10
    assert StockMovement.objects.filter(product=product).count() == 1


@pytest.mark.django_db
def test_failed_movement_rolls_back_initial_stock(product):
    with mock.patch.object(StockMovement.objects, "create", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError):
            stock.set_initial_stock(product, 10)
    assert current_stock(product) == 0


@pytest.mark.django_db
def test_reserve_reduces_stock_and_records_a_movement(product):
    stock.set_initial_stock(product, 10)
    stock.reserve(product, 4)
    assert current_stock(product) == 6
    movement = StockMovement.objects.get(reason=StockMovement.Reason.RESERVE)
    assert movement.change == -4


@pytest.mark.django_db
def test_reserve_never_takes_stock_below_zero(product):
    stock.set_initial_stock(product, 3)
    with pytest.raises(stock.InsufficientStock):
        stock.reserve(product, 4)
    assert current_stock(product) == 3
    assert not StockMovement.objects.filter(reason=StockMovement.Reason.RESERVE).exists()


@pytest.mark.django_db
def test_release_returns_units_and_records_a_movement(product):
    stock.set_initial_stock(product, 10)
    stock.reserve(product, 4)
    stock.release(product, 4)
    assert current_stock(product) == 10
    movement = StockMovement.objects.get(reason=StockMovement.Reason.RELEASE)
    assert movement.change == 4


@pytest.mark.django_db
@pytest.mark.parametrize("bad", [0, -1, 1.5, "2", True, None])
def test_reserve_and_release_accept_positive_whole_numbers_only(product, bad):
    stock.set_initial_stock(product, 10)
    with pytest.raises(stock.InvalidQuantity):
        stock.reserve(product, bad)
    with pytest.raises(stock.InvalidQuantity):
        stock.release(product, bad)
    assert current_stock(product) == 10


@pytest.mark.django_db
def test_initial_stock_accepts_zero_but_not_negative(product):
    stock.set_initial_stock(product, 0)
    assert current_stock(product) == 0
    other = Product.objects.create(
        category=product.category, name="Other", slug="other", sku="TEA-OTH", price=Decimal("1.00")
    )
    with pytest.raises(stock.InvalidQuantity):
        stock.set_initial_stock(other, -1)


@pytest.mark.django_db
def test_ordinary_save_cannot_overwrite_a_stock_change(product):
    stock.set_initial_stock(product, 10)
    stale = Product.objects.get(pk=product.pk)  # loaded before a reservation
    stock.reserve(product, 4)  # another request reserves stock
    stale.name = "Renamed"
    stale.save()
    fresh = Product.objects.get(pk=product.pk)
    assert fresh.name == "Renamed"
    assert fresh.stock == 6


# ---- manual adjustment (Phase 5; see docs/ARCHITECTURE.md, "Stock service") ----

@pytest.mark.django_db
def test_positive_adjustment_increases_stock_and_records_a_movement(product):
    stock.set_initial_stock(product, 5)
    stock.adjust(product, 3, note="Found extra units in the stockroom")
    assert current_stock(product) == 8
    movement = StockMovement.objects.get(product=product, reason=StockMovement.Reason.ADJUSTMENT)
    assert movement.change == 3
    assert movement.note == "Found extra units in the stockroom"


@pytest.mark.django_db
def test_negative_adjustment_decreases_stock(product):
    stock.set_initial_stock(product, 5)
    stock.adjust(product, -2, note="Damaged in storage")
    assert current_stock(product) == 3


@pytest.mark.django_db
def test_negative_adjustment_cannot_take_stock_below_zero(product):
    stock.set_initial_stock(product, 5)
    with pytest.raises(stock.InsufficientStock):
        stock.adjust(product, -6, note="Too many")
    assert current_stock(product) == 5


@pytest.mark.django_db
def test_adjustment_requires_a_non_empty_reason(product):
    stock.set_initial_stock(product, 5)
    with pytest.raises(stock.AdjustmentReasonRequired):
        stock.adjust(product, 2, note="")
    with pytest.raises(stock.AdjustmentReasonRequired):
        stock.adjust(product, 2, note="   ")
    assert current_stock(product) == 5


@pytest.mark.django_db
def test_adjustment_cannot_be_zero(product):
    stock.set_initial_stock(product, 5)
    with pytest.raises(stock.InvalidQuantity):
        stock.adjust(product, 0, note="No change")
