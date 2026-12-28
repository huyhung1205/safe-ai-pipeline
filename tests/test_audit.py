"""Tests for Audit logger (A). AI Attribution: Claude Code (Claude Opus 5.5) viết."""

import json

from src.audit.logger import AUDIT_FIELDS, log_audit


def _read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_appends_valid_jsonl_lines(tmp_path):
    path = tmp_path / "reports" / "audit_log.jsonl"   # thư mục chưa tồn tại
    for i in range(3):
        log_audit({"request_id": f"REQ-00{i}", "guard_status": "SAFE", "decision": "Accept"}, path=str(path))
    rows = _read(path)
    assert [r["request_id"] for r in rows] == ["REQ-000", "REQ-001", "REQ-002"]


def test_record_has_exactly_the_8_fields(tmp_path):
    path = tmp_path / "audit.jsonl"
    log_audit({"request_id": "REQ-001"}, path=str(path))
    row = _read(path)[0]
    assert tuple(row) == AUDIT_FIELDS
    assert row["timestamp"]                      # tự sinh
    assert row["redaction_actions"] == []
    assert row["model"] is None


def test_never_logs_raw_input_or_extra_fields(tmp_path):
    path = tmp_path / "audit.jsonl"
    log_audit({
        "request_id": "REQ-002",
        "raw_input": "api_key=sk-1234567890abcdef",
        "sanitized_input": "...",
        "guard_status": "REDACTED",
        "redaction_actions": ["masked_api_key"],
    }, path=str(path))
    text = path.read_text(encoding="utf-8")
    assert "sk-1234567890abcdef" not in text and "raw_input" not in text


def test_keeps_given_values_and_vietnamese_text(tmp_path):
    path = tmp_path / "audit.jsonl"
    record = {
        "timestamp": "2026-12-28T10:00:00+00:00",
        "request_id": "REQ-003",
        "guard_status": "BLOCKED",
        "redaction_actions": ["blocked_confidential"],
        "prompt_template": None,
        "model": None,
        "decision": "Reject",
        "attribution": {"tool": "Claude Code", "purpose": "Dừng pipeline", "ai_part": "code", "human_part": "duyệt"},
    }
    log_audit(record, path=str(path))
    assert _read(path)[0] == record
    assert "Dừng pipeline" in path.read_text(encoding="utf-8")   # ensure_ascii=False
