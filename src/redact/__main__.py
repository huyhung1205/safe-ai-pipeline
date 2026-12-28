"""Chạy Guard + Redact qua 10 mẫu samples/s4_samples.json và xuất reports/redaction_log.json.

Dùng (từ thư mục gốc repo):  python -m src.redact
Exit code 1 nếu có mẫu cho kết quả khác với scenario mong đợi.

AI Attribution: Claude Code (Claude Opus 5.5) viết; người làm duyệt plan và kiểm tra kết quả.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.guard.input_guard import check_input
from src.redact.redactor import BLOCKED, classify_and_redact

SAMPLES = Path("samples/s4_samples.json")
REPORT = Path("reports/redaction_log.json")


def run_samples(samples_path: Path = SAMPLES, report_path: Path = REPORT) -> dict:
    samples = json.loads(samples_path.read_text(encoding="utf-8"))
    results = []
    for s in samples:
        ok, reason = check_input(s["raw_input"])
        if ok:
            r = classify_and_redact(s["raw_input"])
        else:
            r = {"guard_status": BLOCKED, "sanitized_input": "", "redaction_actions": [f"guard:{reason}"]}
        results.append({
            "id": s["id"],
            "task_type": s["task_type"],
            "expected_scenario": s["scenario"],
            "guard_check": reason,
            "guard_status": r["guard_status"],
            "redaction_actions": r["redaction_actions"],
            "sanitized_input": r["sanitized_input"],
            "match": r["guard_status"] == s["scenario"].upper(),
        })

    counts = {}
    for r in results:
        counts[r["guard_status"]] = counts.get(r["guard_status"], 0) + 1
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generated_by": "python -m src.redact",
        "source": str(samples_path).replace("\\", "/"),
        "summary": {
            "total": len(results),
            "by_status": counts,
            "matched": sum(r["match"] for r in results),
            "all_match": all(r["match"] for r in results),
        },
        "results": results,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    report = run_samples()
    for r in report["results"]:
        mark = "OK  " if r["match"] else "FAIL"
        print(f"{mark} {r['id']} expected={r['expected_scenario']:<8} got={r['guard_status']:<8} {r['redaction_actions']}")
    s = report["summary"]
    print(f"{s['matched']}/{s['total']} matched -> {REPORT}")
    return 0 if s["all_match"] else 1


if __name__ == "__main__":
    sys.exit(main())
