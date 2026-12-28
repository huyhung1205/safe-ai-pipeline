"""JSON Schema validator cho output của AI (Task C)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft7Validator

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "output_schema.json"


def _load_validator(schema_path: Path = SCHEMA_PATH) -> Draft7Validator:
    """Tải JSON Schema và khởi tạo Draft7Validator."""
    with schema_path.open("r", encoding="utf-8") as f:
        schema = json.load(f)
    Draft7Validator.check_schema(schema)
    return Draft7Validator(schema)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict:
    """Reject duplicate keys rather than silently keeping the last value."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    """NaN and Infinity are not valid JSON constants."""
    raise ValueError("non-finite JSON constant")


def _format_error(error: Any) -> str:
    """Chuẩn hóa thông báo lỗi theo 4 nhóm bắt buộc: syntax, missing field, enum, length."""
    field = ".".join(str(p) for p in error.absolute_path) or "<root>"
    if error.validator == "required":
        return f"missing field: {error.message}"
    if error.validator == "enum":
        return f"enum error at '{field}': expected one of {error.validator_value}"
    if error.validator in ("minLength", "maxLength"):
        return f"length error at '{field}': {error.validator}={error.validator_value}"
    # Avoid copying raw AI output (including potentially sensitive data) into logs.
    return f"schema error ({error.validator}) at '{field}'"


def validate_output(raw_text: str) -> dict:
    """Parse và validate chuỗi JSON từ AI theo schemas/output_schema.json.

    Bắt đủ 4 lỗi bắt buộc: syntax, missing field, enum, length.

    Returns:
        {"valid": bool, "errors": list[str], "parsed": dict | None}
    """
    if not isinstance(raw_text, str):
        return {
            "valid": False,
            "errors": ["syntax error: input must be a JSON string"],
            "parsed": None,
        }

    try:
        parsed = json.loads(
            raw_text, object_pairs_hook=_unique_object, parse_constant=_reject_constant
        )
    except json.JSONDecodeError as exc:
        return {
            "valid": False,
            "errors": [f"syntax error: {exc.msg} (line {exc.lineno}, col {exc.colno})"],
            "parsed": None,
        }
    except (ValueError, RecursionError):
        return {
            "valid": False,
            "errors": ["syntax error: invalid or excessively nested JSON"],
            "parsed": None,
        }

    if not isinstance(parsed, dict):
        return {
            "valid": False,
            "errors": ["syntax error: root JSON value must be an object"],
            "parsed": None,
        }

    validator = _load_validator()
    errors = [_format_error(err) for err in validator.iter_errors(parsed)]
    if errors:
        return {
            "valid": False,
            "errors": errors,
            "parsed": None,
        }

    return {
        "valid": True,
        "errors": [],
        "parsed": parsed,
    }
