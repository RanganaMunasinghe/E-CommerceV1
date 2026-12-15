from decimal import Decimal

from apps.core.templatetags.money import money


def test_money_formats_with_currency_code_and_two_decimals():
    assert money(Decimal("1200"), "LKR") == "LKR 1,200.00"
    assert money(Decimal("650.5"), "LKR") == "LKR 650.50"


def test_money_rounds_half_up_and_handles_empty_values():
    assert money(Decimal("10.005"), "LKR") == "LKR 10.01"
    assert money(None, "LKR") == ""
    assert money("", "LKR") == ""


def test_money_never_uses_float_rounding():
    # 0.1 + 0.2 is 0.30000000000000004 as a float; the Decimal path shows 0.30.
    assert money(Decimal("0.1") + Decimal("0.2"), "LKR") == "LKR 0.30"
