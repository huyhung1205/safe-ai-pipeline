"""Tests cho JSON Schema validator và QA Gate (Task C)."""

from __future__ import annotations

import json

import pytest

from src.qa.qa_gate import calculate_discount_amount, check_discount_logic, evaluate_qa
from src.validator.json_validator import validate_output


def _valid_payload() -> dict:
    return {
        "task_type": "review",
        "summary": "Kiểm tra hàm tính giảm giá hợp lệ.",
        "code": "def discount(x):\n    return x * 5 // 100",
        "reason": "Đáp ứng đủ các biên giá trị và làm tròn xuống.",
    }


def test_validate_output_valid() -> None:
    raw = json.dumps(_valid_payload(), ensure_ascii=False)
    result = validate_output(raw)
    assert result["valid"] is True
    assert result["errors"] == []
    assert result["parsed"] == _valid_payload()


def test_validate_output_syntax_error() -> None:
    raw = '{"task_type": "debug", "summary": "broken json"'
    result = validate_output(raw)
    assert result["valid"] is False
    assert result["parsed"] is None
    assert any("syntax" in err.lower() for err in result["errors"])


def test_validate_output_missing_field_error() -> None:
    payload = _valid_payload()
    del payload["reason"]
    result = validate_output(json.dumps(payload, ensure_ascii=False))
    assert result["valid"] is False
    assert result["parsed"] is None
    assert any("missing field" in err.lower() for err in result["errors"])


def test_validate_output_enum_error() -> None:
    payload = _valid_payload()
    payload["task_type"] = "translate"
    result = validate_output(json.dumps(payload, ensure_ascii=False))
    assert result["valid"] is False
    assert result["parsed"] is None
    assert any("enum" in err.lower() for err in result["errors"])


def test_validate_output_length_error() -> None:
    payload = _valid_payload()
    payload["summary"] = "ok"  # minLength is 5
    result = validate_output(json.dumps(payload, ensure_ascii=False))
    assert result["valid"] is False
    assert result["parsed"] is None
    assert any("length" in err.lower() for err in result["errors"])


def test_evaluate_qa_decisions() -> None:
    valid_res = {"valid": True, "errors": [], "parsed": _valid_payload()}
    invalid_res = {"valid": False, "errors": ["syntax error"], "parsed": None}

    assert evaluate_qa(valid_res, True) == {
        "syntax": "PASS",
        "logic": "PASS",
        "decision": "Accept",
    }
    assert evaluate_qa(valid_res, False) == {
        "syntax": "PASS",
        "logic": "FAIL",
        "decision": "Fix",
    }
    assert evaluate_qa(invalid_res, True) == {
        "syntax": "FAIL",
        "logic": "PASS",
        "decision": "Reject",
    }
    assert evaluate_qa(invalid_res, False) == {
        "syntax": "FAIL",
        "logic": "FAIL",
        "decision": "Reject",
    }


@pytest.mark.parametrize("task_type", ["debug", "review", "generate"])
def test_valid_task_types(task_type: str) -> None:
    payload = _valid_payload() | {"task_type": task_type}
    assert validate_output(json.dumps(payload))["valid"] is True


@pytest.mark.parametrize("field", ["task_type", "summary", "code", "reason"])
def test_all_required_fields(field: str) -> None:
    payload = _valid_payload()
    del payload[field]
    result = validate_output(json.dumps(payload))
    assert result["valid"] is False
    assert result["parsed"] is None
    assert any(error.startswith("missing field:") and field in error for error in result["errors"])


@pytest.mark.parametrize(("field", "minimum", "maximum"), [
    ("summary", 5, 300),
    ("reason", 5, 500),
])
def test_length_boundaries(field: str, minimum: int, maximum: int) -> None:
    for length in (minimum, maximum):
        payload = _valid_payload() | {field: "x" * length}
        assert validate_output(json.dumps(payload))["valid"] is True
    for length in (minimum - 1, maximum + 1):
        payload = _valid_payload() | {field: "x" * length}
        result = validate_output(json.dumps(payload))
        assert result["valid"] is False
        assert result["parsed"] is None
        assert any(error.startswith("length error") and field in error for error in result["errors"])


@pytest.mark.parametrize("task_type", ["debug", "review", "generate"])
@pytest.mark.parametrize("length", [0, 1, 10_000, 10_001])
def test_code_length_by_task(task_type: str, length: int) -> None:
    payload = _valid_payload() | {"task_type": task_type, "code": "x" * length}
    result = validate_output(json.dumps(payload))
    if length > 10_000 or (task_type == "generate" and length == 0):
        assert result["valid"] is False
        assert result["parsed"] is None
        assert any(err.startswith("length error at 'code'") for err in result["errors"])
    else:
        assert result == {"valid": True, "errors": [], "parsed": payload}


@pytest.mark.parametrize("task_type", ["debug", "review", "generate"])
def test_code_must_be_a_string(task_type: str) -> None:
    payload = _valid_payload() | {"task_type": task_type, "code": None}
    result = validate_output(json.dumps(payload))
    assert result["valid"] is False
    assert result["parsed"] is None
    assert any("type" in err and "code" in err for err in result["errors"])


@pytest.mark.parametrize("raw", ["", "[]", "null", "true", '"string"', "```json\n{}\n```", "{}{}"])
def test_rejects_non_object_or_wrapped_json(raw: str) -> None:
    result = validate_output(raw)
    assert result["valid"] is False
    assert result["parsed"] is None
    assert result["errors"][0].startswith("syntax error:")


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_rejects_non_json_constants(constant: str) -> None:
    raw = json.dumps(_valid_payload()).replace('"review"', constant)
    result = validate_output(raw)
    assert result["valid"] is False
    assert result["parsed"] is None
    assert result["errors"][0].startswith("syntax error:")


def test_rejects_duplicate_keys() -> None:
    raw = json.dumps(_valid_payload())[:-1] + ', "task_type": "debug"}'
    result = validate_output(raw)
    assert result["valid"] is False
    assert result["parsed"] is None
    assert result["errors"][0].startswith("syntax error:")


def test_reports_multiple_schema_errors_without_echoing_values() -> None:
    payload = _valid_payload() | {"task_type": "secret-value", "summary": "x", "code": 123}
    del payload["reason"]
    payload["extra"] = "secret-value"
    result = validate_output(json.dumps(payload))
    assert result["valid"] is False
    assert result["parsed"] is None
    assert len(result["errors"]) == 5
    assert "secret-value" not in str(result["errors"])


def test_qa_rejects_non_boolean_validation_status() -> None:
    assert evaluate_qa({"valid": "false"}, True)["decision"] == "Reject"
    assert evaluate_qa({"valid": True}, "false")["decision"] == "Fix"


def test_validator_oracle_qa_gate_integration() -> None:
    validation = validate_output(json.dumps(_valid_payload()))
    assert evaluate_qa(validation, check_discount_logic(calculate_discount_amount))["decision"] == "Accept"
    assert evaluate_qa(validation, check_discount_logic(lambda amount, date: 0))["decision"] == "Fix"
    assert evaluate_qa(validate_output("{"), False)["decision"] == "Reject"
