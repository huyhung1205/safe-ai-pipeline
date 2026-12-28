"""Step 8 - Audit & Attribution log (Session 3).

Ghi nối (append) mỗi lần chạy pipeline thành một dòng JSON trong
reports/audit_log.jsonl.

AI Attribution
- Công cụ: Claude Code (Claude Opus 5.5) viết code theo docs/TASK_A_SECURITY.md.
- Mục đích: lưu vết model, prompt version, quyết định và AI attribution của mỗi lần chạy.
- Phần do người làm: chọn yêu cầu theo docs của repo, duyệt plan, kiểm tra kết quả test.
- Kiểm tra: tests/test_audit.py.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

# Đúng 8 trường theo docs/TASK_A_SECURITY.md. Chỉ các trường này được ghi,
# nên raw_input (và mọi trường khác) không bao giờ lọt vào log.
AUDIT_FIELDS = (
    "timestamp",
    "request_id",
    "guard_status",
    "redaction_actions",
    "prompt_template",
    "model",
    "decision",
    "attribution",
)

# Các key đã chốt của trường `attribution` (B điền trong main.py).
ATTRIBUTION_KEYS = ("tool", "purpose", "ai_part", "human_part")


def log_audit(record: dict, path: str = "reports/audit_log.jsonl") -> None:
    """Ghi nối một bản ghi audit (1 dòng JSON). Trường thiếu được ghi là null."""
    entry = {field: record.get(field) for field in AUDIT_FIELDS}
    if not entry["timestamp"]:
        entry["timestamp"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if entry["redaction_actions"] is None:
        entry["redaction_actions"] = []

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
