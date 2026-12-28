"""QA Gate đánh giá output AI và gán nhãn Accept / Fix / Reject (Task C)."""

from __future__ import annotations

from collections.abc import Callable


HOLIDAYS = {"01/01", "30/04", "01/05", "02/09"}
MAX_DISCOUNT_RATE = 18


def calculate_discount_rate(amount: int, date_str: str | None = None) -> int:
    """Reference discount rate in percent (date format DD/MM)."""
    if amount < 0:
        raise ValueError("amount must be non-negative")

    if amount >= 10_000_000:
        rate = 15
    elif amount >= 5_000_000:
        rate = 10
    elif amount >= 1_000_000:
        rate = 5
    else:
        rate = 0

    if date_str in HOLIDAYS and amount >= 1_000_000:
        rate += 5
    return min(rate, MAX_DISCOUNT_RATE)


def calculate_discount_amount(amount: int, date_str: str | None = None) -> int:
    """Reference discount amount in whole VND, rounded down."""
    return amount * calculate_discount_rate(amount, date_str) // 100


# Fixed expected results, independent of the reference implementation.
DISCOUNT_CASES = (
    (0, "15/06", 0),
    (999_999, "15/06", 0),
    (1_000_000, "15/06", 50_000),
    (1_000_019, "15/06", 50_000),
    (4_999_999, "15/06", 249_999),
    (5_000_000, "15/06", 500_000),
    (9_999_999, "15/06", 999_999),
    (10_000_000, "15/06", 1_500_000),
    (20_000_000, "15/06", 3_000_000),
    (10_000_005, "02/09", 1_800_000),
    *(
        (amount, holiday, expected)
        for holiday in ("01/01", "30/04", "01/05", "02/09")
        for amount, expected in (
            (999_999, 0),
            (1_000_000, 100_000),
            (5_000_000, 750_000),
            (10_000_000, 1_800_000),
            (20_000_000, 3_600_000),
        )
    ),
)


def check_discount_logic(candidate: Callable[[int, str], int]) -> bool:
    """Compare a trusted callable (amount, DD/MM) -> whole VND with the oracle.

    Do not execute raw model-generated code here. The integration layer must
    supply a trusted callable or evaluate untrusted code in isolation.
    """
    try:
        for amount, date_str, expected in DISCOUNT_CASES:
            actual = candidate(amount, date_str)
            if type(actual) is not int or actual != expected:
                return False

        for date_str in ("15/06", "01/01"):
            try:
                candidate(-1, date_str)
            except ValueError:
                continue
            return False
    except Exception:
        return False
    return True


def evaluate_qa(validation_result: dict, logic_passed: bool) -> dict:
    """Đánh giá kết quả kiểm định cú pháp/schema và kiểm định logic nghiệp vụ.

    Quy tắc gán nhãn:
    - syntax PASS + logic PASS -> "Accept"
    - syntax PASS + logic FAIL -> "Fix"
    - syntax FAIL -> "Reject"

    Returns:
        {
            "syntax": "PASS" | "FAIL",
            "logic": "PASS" | "FAIL",
            "decision": "Accept" | "Fix" | "Reject",
        }
    """
    syntax_passed = validation_result.get("valid") is True
    logic_ok = logic_passed is True

    syntax_status = "PASS" if syntax_passed else "FAIL"
    logic_status = "PASS" if logic_ok else "FAIL"

    if not syntax_passed:
        decision = "Reject"
    elif logic_ok:
        decision = "Accept"
    else:
        decision = "Fix"

    return {
        "syntax": syntax_status,
        "logic": logic_status,
        "decision": decision,
    }
