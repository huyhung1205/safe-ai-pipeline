"""Tests cho bộ kiểm tra logic thực tế của code AI (src/qa/logic_checker.py)."""

from __future__ import annotations

from src.qa.logic_checker import evaluate_code_logic
from src.qa.qa_gate import evaluate_qa

VALID_DISCOUNT_CODE = """
HOLIDAYS = {"01/01", "30/04", "01/05", "02/09"}

def calculate_discount(amount, date_str=None):
    if amount < 0:
        raise ValueError("amount must be negative-checked")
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
    return amount * min(rate, 18) // 100
"""


def test_valid_discount_code_accept() -> None:
    passed, mode, detail = evaluate_code_logic(
        "Review calculate_discount",
        {"task_type": "review", "code": VALID_DISCOUNT_CODE},
    )
    assert passed is True
    assert mode == "discount_sandbox"
    assert "passed" in detail
    qa = evaluate_qa({"valid": True}, passed)
    assert qa["decision"] == "Accept"


def test_wrong_discount_rate_returns_fix() -> None:
    wrong_code = "def calculate_discount(amount, date_str=None):\n    return 0\n"
    passed, mode, detail = evaluate_code_logic(
        "Review calculate_discount",
        {"task_type": "review", "code": wrong_code},
    )
    assert passed is False
    assert mode == "discount_sandbox"
    assert "expected" in detail
    qa = evaluate_qa({"valid": True}, passed)
    assert qa == {"syntax": "PASS", "logic": "FAIL", "decision": "Fix"}


def test_missing_negative_check_returns_fix() -> None:
    code = """
def calculate_discount(amount, date_str=None):
    if amount < 0:
        return 0
    if amount >= 10_000_000:
        rate = 15
    elif amount >= 5_000_000:
        rate = 10
    elif amount >= 1_000_000:
        rate = 5
    else:
        rate = 0
    if date_str in {"01/01", "30/04", "01/05", "02/09"} and amount >= 1_000_000:
        rate += 5
    return amount * min(rate, 18) // 100
"""
    passed, mode, detail = evaluate_code_logic(
        "Review calculate_discount",
        {"task_type": "review", "code": code},
    )
    assert passed is False
    assert mode == "discount_sandbox"
    assert "ValueError" in detail


def test_blocks_unsafe_import() -> None:
    evil_code = "import os\ndef calculate_discount(amount, date_str=None):\n    return 0\n"
    passed, mode, detail = evaluate_code_logic(
        "Review calculate_discount",
        {"task_type": "review", "code": evil_code},
    )
    assert passed is False
    assert mode == "discount_sandbox"
    assert "blocked import" in detail


def test_timeout_infinite_loop() -> None:
    loop_code = "def calculate_discount(amount, date_str=None):\n    while True:\n        pass\n"
    passed, mode, detail = evaluate_code_logic(
        "Review calculate_discount",
        {"task_type": "review", "code": loop_code},
    )
    assert passed is False
    assert mode == "discount_sandbox"
    assert "timeout" in detail


def test_python_syntax_check() -> None:
    ok, mode, _ = evaluate_code_logic("Debug binarySearch", {"code": "def f(x):\n    return x + 1"})
    assert (ok, mode) == (True, "python_syntax")

    bad, mode, detail = evaluate_code_logic("Debug binarySearch", {"code": "def f(x)\n    return x"})
    assert bad is False
    assert mode == "python_syntax"
    assert "syntax error" in detail


def test_non_python_sql_skipped() -> None:
    sql = "SELECT * FROM customers c WHERE c.email = '[REDACTED_EMAIL]';"
    ok, mode, _ = evaluate_code_logic("Optimize SQL", {"code": sql})
    assert (ok, mode) == (True, "non_python_skipped")


def test_invalid_parsed_none() -> None:
    ok, mode, _ = evaluate_code_logic("Anything", None)
    assert (ok, mode) == (False, "skipped_invalid_json")


def test_pytest_file_referencing_discount_uses_syntax_check() -> None:
    pytest_code = (
        "import pytest\n\n"
        "def test_discount_zero():\n"
        "    assert 0 == 0\n"
    )
    ok, mode, detail = evaluate_code_logic(
        "Viết bộ test pytest cho hàm calculate_discount(amount, date)",
        {"code": pytest_code},
    )
    assert (ok, mode, detail) == (True, "python_syntax", "valid python syntax")


def test_discount_impl_with_inline_test_still_uses_sandbox() -> None:
    mixed_code = (
        "def calculate_discount(amount, date_str=None):\n"
        "    return 0\n\n"
        "def test_dummy():\n"
        "    assert True\n"
    )
    ok, mode, detail = evaluate_code_logic(
        "Viết calculate_discount kèm test",
        {"code": mixed_code},
    )
    assert ok is False
    assert mode == "discount_sandbox"
    assert "expected" in detail
