"""Tests for Input Guard (A). AI Attribution: Claude Code (Claude Opus 5.5) viết."""

import pytest

from src.guard.input_guard import MAX_INPUT_CHARS, check_input, estimate_tokens


def test_valid_input():
    assert check_input("Review hàm calculate_discount") == (True, "OK")


@pytest.mark.parametrize("raw", ["", "   ", "\n\t "])
def test_empty_input_blocked(raw):
    ok, reason = check_input(raw)
    assert ok is False and "Empty" in reason


def test_max_length_boundary():
    assert check_input("a" * MAX_INPUT_CHARS) == (True, "OK")
    ok, reason = check_input("a" * (MAX_INPUT_CHARS + 1))
    assert ok is False and "too long" in reason


@pytest.mark.parametrize("raw", [None, 123, ["text"]])
def test_non_string_blocked(raw):
    ok, reason = check_input(raw)
    assert ok is False and "string" in reason


def test_estimate_tokens_vietnamese_is_conservative():
    # Session 1: câu tiếng Việt 53 ký tự = 16 token thực tế
    assert estimate_tokens("x" * 53) >= 16
