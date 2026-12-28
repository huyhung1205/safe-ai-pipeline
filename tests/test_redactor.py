"""Tests for Classify & Redact (A). AI Attribution: Claude Code (Claude Opus 5.5) viết.

Một phần test case chuyển từ bộ test Session 3 (mask-sensitive.js / test.js).
"""

import json
from pathlib import Path

import pytest

from src.redact.redactor import classify_and_redact

SAMPLES = json.loads(Path("samples/s4_samples.json").read_text(encoding="utf-8"))

# Chuỗi nhạy cảm cài trong từng mẫu REDACTED: không được còn trong sanitized_input.
PLANTED_SECRETS = {
    "M02": ["an.nguyen@khachhang.example", "binh.le@khachhang.example", "0900000123"],
    "M03": ["admin@fpt.com", "0912345678", "sk-1234567890abcdef"],
    "M04": ["Nova@Kho#2026"],
    "M06": ["binh.le@khachhang.example", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"],
}


# --- Từng mẫu regex ---------------------------------------------------------

@pytest.mark.parametrize("raw, expected, action", [
    # Từ bộ test Session 3
    ("Liên hệ a.b@fpt.com", "Liên hệ [REDACTED_EMAIL]", "masked_email"),
    ("Gọi 0912345678", "Gọi [REDACTED_PHONE]", "masked_phone"),
    ("Gọi +84912345678", "Gọi [REDACTED_PHONE]", "masked_phone"),
    ("Gọi +84 987 654 321", "Gọi [REDACTED_PHONE]", "masked_phone"),
    ("key: sk-abc123XYZ456", "key: [REDACTED_API_KEY]", "masked_api_key"),
    # Mẫu mới
    ("api_key=abcd1234efgh", "api_key=[REDACTED_API_KEY]", "masked_api_key"),
    ("password=Secret#123", "password=[REDACTED_PASSWORD]", "masked_password"),
    ('pwd: "p@ss w0rd"', "pwd: [REDACTED_PASSWORD]", "masked_password"),
    ("mật khẩu: abc123", "mật khẩu: [REDACTED_PASSWORD]", "masked_password"),
    ("postgresql://app:P@ss#1@db.example.com:5432/app",
     "postgresql://app:[REDACTED_PASSWORD]@db.example.com:5432/app", "masked_password"),
    ("Authorization: Bearer abcdef1234567890", "Authorization: Bearer [REDACTED_TOKEN]", "masked_token"),
    ("access_token=xyz987654321", "access_token=[REDACTED_TOKEN]", "masked_token"),
    ("jwt eyJhbGciOiJI.eyJzdWIiOiI5.c2lnbmF0dXJl", "jwt [REDACTED_TOKEN]", "masked_token"),
])
def test_single_pattern(raw, expected, action):
    r = classify_and_redact(raw)
    assert r["guard_status"] == "REDACTED"
    assert r["sanitized_input"] == expected
    assert r["redaction_actions"] == [action]


@pytest.mark.parametrize("raw", [
    "Mã đơn 2026121400",                     # Session 3: không phải SĐT
    "Đơn 999.999 đồng không được giảm giá",
    "Ngày 2026-12-01, IP 203.0.113.45",
    "Cùng một token, request sau bị 401",    # chữ "token" không kèm giá trị
])
def test_safe_text_unchanged(raw):
    assert classify_and_redact(raw) == {"guard_status": "SAFE", "sanitized_input": raw, "redaction_actions": []}


def test_multiple_patterns_and_fixed_action_order():
    r = classify_and_redact("user=admin@fpt.com, phone=0912345678, api_key=sk-1234567890abcdef")
    assert r["sanitized_input"] == "user=[REDACTED_EMAIL], phone=[REDACTED_PHONE], api_key=[REDACTED_API_KEY]"
    assert r["redaction_actions"] == ["masked_api_key", "masked_email", "masked_phone"]


# --- BLOCKED ----------------------------------------------------------------

@pytest.mark.parametrize("raw", [
    "CONFIDENTIAL: thuật toán định giá",
    "confidential roadmap",
    "Proprietary scoring model",
    "Thuật toán độc quyền của công ty",
    "TÀI LIỆU NỘI BỘ - KHÔNG CHIA SẺ RA NGOÀI",
    "-----BEGIN RSA PRIVATE KEY-----\nMIIE...",
])
def test_blocked_confidential(raw):
    r = classify_and_redact(raw)
    assert r["guard_status"] == "BLOCKED"
    assert r["sanitized_input"] == ""          # không gì đi tiếp tới LLM / log
    assert r["redaction_actions"] == ["blocked_confidential"]


def test_blocked_wins_over_redaction():
    r = classify_and_redact("CONFIDENTIAL: liên hệ a@b.com")
    assert r["guard_status"] == "BLOCKED" and "a@b.com" not in r["sanitized_input"]


# --- 10 mẫu S4 --------------------------------------------------------------

def test_samples_file_contract():
    assert [s["id"] for s in SAMPLES] == [f"M{i:02d}" for i in range(1, 11)]
    for s in SAMPLES:
        assert set(s) == {"id", "scenario", "task_type", "raw_input"}
        assert s["scenario"] in {"safe", "redacted", "blocked"}
        assert s["task_type"] in {"debug", "review", "generate"}
        assert s["raw_input"].strip()
    assert {s["scenario"] for s in SAMPLES} == {"safe", "redacted", "blocked"}


@pytest.mark.parametrize("sample", SAMPLES, ids=[s["id"] for s in SAMPLES])
def test_sample_matches_scenario(sample):
    assert classify_and_redact(sample["raw_input"])["guard_status"] == sample["scenario"].upper()


@pytest.mark.parametrize("sample_id, secrets", PLANTED_SECRETS.items())
def test_no_planted_secret_leaks(sample_id, secrets):
    raw = next(s["raw_input"] for s in SAMPLES if s["id"] == sample_id)
    out = classify_and_redact(raw)["sanitized_input"]
    for secret in secrets:
        assert secret in raw, f"{sample_id}: test data out of date ({secret!r} not in sample)"
        assert secret not in out, f"{sample_id}: leaked {secret!r}"


def test_redaction_report_generated(tmp_path):
    from src.redact.__main__ import run_samples

    report_path = tmp_path / "redaction_log.json"
    report = run_samples(report_path=report_path)
    assert report_path.exists()
    assert report["summary"]["total"] == 10
    assert report["summary"]["all_match"] is True
