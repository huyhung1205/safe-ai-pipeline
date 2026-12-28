"""Tests oracle cho bài toán Discount (Task C)."""

from __future__ import annotations

import pytest

from src.qa.qa_gate import (
    DISCOUNT_CASES,
    calculate_discount_amount,
    calculate_discount_rate,
    check_discount_logic,
)


@pytest.mark.parametrize(
    ("amount", "expected_rate"),
    [
        (0, 0),
        (999_999, 0),
        (1_000_000, 5),
        (4_999_999, 5),
        (5_000_000, 10),
        (9_999_999, 10),
        (10_000_000, 15),
    ],
)
def test_discount_rate_boundaries(amount: int, expected_rate: int) -> None:
    assert calculate_discount_rate(amount) == expected_rate


@pytest.mark.parametrize("holiday", ["01/01", "30/04", "01/05", "02/09"])
def test_holiday_bonus_applies_when_eligible(holiday: str) -> None:
    assert calculate_discount_rate(999_999, holiday) == 0
    assert calculate_discount_rate(1_000_000, holiday) == 10
    assert calculate_discount_rate(5_000_000, holiday) == 15
    # 15% + 5% = 20% -> cap tối đa 18%
    assert calculate_discount_rate(10_000_000, holiday) == 18


def test_discount_amount_floors_to_dong() -> None:
    # 1_000_005 * 5 / 100 = 50_000.25 -> làm tròn xuống 50_000
    assert calculate_discount_amount(1_000_005) == 50_000
    # 10_000_001 * 18 / 100 = 1_800_000.18 -> làm tròn xuống 1_800_000
    assert calculate_discount_amount(10_000_001, "02/09") == 1_800_000


def test_negative_amount_raises_value_error() -> None:
    with pytest.raises(ValueError):
        calculate_discount_rate(-1)
    with pytest.raises(ValueError):
        calculate_discount_amount(-100_000, "01/01")


@pytest.mark.parametrize(("amount", "date_str", "expected"), DISCOUNT_CASES)
def test_discount_amount_against_oracle(amount: int, date_str: str, expected: int) -> None:
    assert calculate_discount_amount(amount, date_str) == expected


def test_oracle_accepts_reference_implementation() -> None:
    assert check_discount_logic(calculate_discount_amount) is True


def test_oracle_rejects_wrong_rate() -> None:
    assert check_discount_logic(lambda amount, date: 0) is False


def test_oracle_rejects_no_negative_validation() -> None:
    def candidate(amount: int, date_str: str) -> int:
        return calculate_discount_amount(max(amount, 0), date_str)

    assert check_discount_logic(candidate) is False


def test_oracle_rejects_wrong_rounding() -> None:
    def candidate(amount: int, date_str: str) -> int:
        return round(amount * calculate_discount_rate(amount, date_str) / 100)

    assert check_discount_logic(candidate) is False


def test_oracle_rejects_float_result() -> None:
    def candidate(amount: int, date_str: str) -> float:
        return float(calculate_discount_amount(amount, date_str))

    assert check_discount_logic(candidate) is False
