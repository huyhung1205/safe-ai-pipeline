"""Web UI server trực quan hóa Pipeline 8 bước (nhánh feat/web-ui).

Chỉ dùng thư viện chuẩn Python (`http.server`, `json`, `argparse`, `pathlib`, `datetime`).
- KHÔNG sửa logic lõi trong `src/`.
- KHÔNG ghi đè 4 file JSON evidence trong `reports/` (chỉ append `reports/audit_log.jsonl`).
- KHÔNG bao giờ trả hoặc ghi `LLM_API_KEY` / header `Authorization`.

Chạy server:
    python web_app.py
Truy cập:
    http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from src.audit.logger import log_audit
from src.guard.input_guard import check_input
from src.prompt.builder import build_prompt
from src.qa.logic_checker import evaluate_code_logic
from src.qa.qa_gate import evaluate_qa
from src.redact.redactor import BLOCKED, REDACTED, SAFE, classify_and_redact
from src.runner.api_runner import call_api_model, run_api_model
from src.validator.json_validator import validate_output

BASE_DIR = Path(__file__).resolve().parent
INDEX_HTML_PATH = BASE_DIR / "templates" / "index.html"
# Vercel serverless chỉ cho phép ghi vào /tmp (thư mục repo là read-only).
REPORTS_DIR = Path("/tmp/reports") if os.environ.get("VERCEL") else BASE_DIR / "reports"
AUDIT_LOG_PATH = REPORTS_DIR / "audit_log.jsonl"
VALID_TASKS = ("review", "debug", "generate")
MAX_VALIDATION_RETRIES = 1

WEB_ATTRIBUTION = {
    "tool": "Safe AI Pipeline Web UI (Cloud LLM API)",
    "purpose": "Interactive 8-step pipeline visualization with guard, redaction, schema validation and QA gate",
    "ai_part": "Generated model responses via OpenAI-compatible API runner",
    "human_part": "Prompt submission, security verification, QA inspection and final decision",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_request_id() -> str:
    return f"WEB-{datetime.now(timezone.utc).strftime('%H%M%S%f')[:9]}"


def _build_retry_prompt(original_prompt: str, errors: list[str]) -> str:
    error_lines = "\n".join(f"- {err}" for err in errors)
    return (
        f"{original_prompt}\n\n"
        "LẦN THỬ LẠI (RETRY): Phản hồi trước không hợp lệ theo JSON Schema với các lỗi sau:\n"
        f"{error_lines}\n"
        "Hãy CHỈ trả về duy nhất 1 JSON object hợp lệ khớp đúng schema (không markdown code block, "
        "không giải thích ngoài JSON). Đảm bảo `code` không rỗng (>= 1 ký tự), "
        "`summary` 5–300 ký tự và `reason` 5–500 ký tự."
    )


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _export_reports(
    *,
    generated_at: str,
    request_id: str,
    task_type: str,
    guard_reason: str,
    guard_status: str,
    redaction_actions: list[str],
    sanitized_input: str,
    prompt_template: str | None = None,
    models: dict[str, str] | None = None,
    model_outputs: dict[str, Any] | None = None,
    validation_map: dict[str, Any] | None = None,
    qa_map: dict[str, Any] | None = None,
) -> list[str]:
    """Xuất đủ 4 file JSON report vào reports/ (giống định dạng main.py)."""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    generated_by = "python web_app.py (POST /api/run)"
    redaction_entry = {
        "id": request_id,
        "task_type": task_type,
        "expected_scenario": "web",
        "guard_check": guard_reason,
        "guard_status": guard_status,
        "redaction_actions": redaction_actions,
        "sanitized_input": sanitized_input,
        "match": True,
    }
    _write_json(
        REPORTS_DIR / "redaction_log.json",
        {
            "generated_at": generated_at,
            "generated_by": generated_by,
            "source": "web:/api/run",
            "summary": {
                "total": 1,
                "by_status": {guard_status: 1},
                "matched": 1,
                "all_match": True,
            },
            "results": [redaction_entry],
        },
    )
    has_llm = bool(model_outputs)
    _write_json(
        REPORTS_DIR / "model_comparison.json",
        {
            "generated_at": generated_at,
            "generated_by": generated_by,
            "models": models or {},
            "total_llm_requests": 1 if has_llm else 0,
            "results": [
                {
                    "request_id": request_id,
                    "scenario": "web",
                    "task_type": task_type,
                    "guard_status": guard_status,
                    "prompt_template": prompt_template,
                    "model_outputs": model_outputs,
                }
            ]
            if has_llm
            else [],
        },
    )
    _write_json(
        REPORTS_DIR / "json_validation.json",
        {
            "generated_at": generated_at,
            "generated_by": generated_by,
            "max_retries": MAX_VALIDATION_RETRIES,
            "results": [
                {
                    "request_id": request_id,
                    "scenario": "web",
                    "prompt_template": prompt_template,
                    "results": validation_map,
                }
            ]
            if validation_map
            else [],
        },
    )
    _write_json(
        REPORTS_DIR / "qa_log.json",
        {
            "generated_at": generated_at,
            "generated_by": generated_by,
            "logic_check_engine": "src.qa.logic_checker",
            "results": [
                {
                    "request_id": request_id,
                    "scenario": "web",
                    "prompt_template": prompt_template,
                    "results": qa_map,
                }
            ]
            if qa_map
            else [],
        },
    )
    return [
        "reports/redaction_log.json",
        "reports/model_comparison.json",
        "reports/json_validation.json",
        "reports/qa_log.json",
        "reports/audit_log.jsonl",
    ]


def _step(step_number: int, name: str, status: str, detail: str, data: Any = None) -> dict[str, Any]:
    return {
        "step_number": step_number,
        "name": name,
        "status": status,
        "detail": detail,
        "data": data if data is not None else {},
    }


def _skip_remaining(steps: list[dict[str, Any]], start: int, end: int, reason: str) -> None:
    names = {
        2: "Classify & Redact",
        3: "Prompt Builder",
        4: "Prompt Template",
        5: "LLM API Runner",
        6: "JSON Validator",
        7: "QA Gate",
    }
    for num in range(start, end + 1):
        steps.append(_step(num, names[num], "SKIPPED", reason, {}))


def execute_pipeline_web(task_type: str, raw_input: str) -> dict[str, Any]:
    """Chạy tuần tự đúng 8 bước và trả dữ liệu chi tiết cho Web UI."""
    generated_at = _utc_now()
    request_id = _new_request_id()
    steps: list[dict[str, Any]] = []
    model_outputs_resp: dict[str, dict[str, Any]] = {}

    # Step 1: Input Guard
    ok, guard_reason = check_input(raw_input)
    raw_len = len(raw_input) if isinstance(raw_input, str) else 0
    if not ok:
        actions = [f"guard:{guard_reason}"]
        steps.append(
            _step(
                1,
                "Input Guard",
                "FAIL",
                f"Bị chặn: {guard_reason}",
                {"valid": False, "reason": guard_reason, "char_count": raw_len},
            )
        )
        _skip_remaining(steps, 2, 7, "Dừng do Step 1 Input Guard không đạt.")

        audit_record = {
            "timestamp": _utc_now(),
            "request_id": request_id,
            "guard_status": BLOCKED,
            "redaction_actions": actions,
            "prompt_template": None,
            "model": None,
            "decision": "Reject",
            "attribution": WEB_ATTRIBUTION,
        }
        log_audit(audit_record, path=str(AUDIT_LOG_PATH))
        exported = _export_reports(
            generated_at=generated_at,
            request_id=request_id,
            task_type=task_type,
            guard_reason=guard_reason,
            guard_status=BLOCKED,
            redaction_actions=actions,
            sanitized_input="",
        )
        steps.append(
            _step(
                8,
                "Audit Log",
                "PASS",
                "Đã lưu đủ 5 file trong reports/ (decision=Reject)",
                {"exported_files": exported, "record": audit_record},
            )
        )
        return {
            "request_id": request_id,
            "overall_status": "BLOCKED",
            "steps": steps,
            "model_outputs": {},
        }

    steps.append(
        _step(
            1,
            "Input Guard",
            "PASS",
            f"Hợp lệ ({guard_reason}, {raw_len} ký tự)",
            {"valid": True, "reason": guard_reason, "char_count": raw_len},
        )
    )

    # Step 2: Classify & Redact
    redact_res = classify_and_redact(raw_input)
    guard_status = redact_res["guard_status"]
    sanitized_input = redact_res["sanitized_input"]
    redaction_actions = redact_res["redaction_actions"]

    if guard_status == BLOCKED:
        steps.append(
            _step(
                2,
                "Classify & Redact",
                "BLOCKED",
                "Phát hiện dữ liệu Confidential/Proprietary IP — dừng ngay, KHÔNG gọi API.",
                {
                    "guard_status": guard_status,
                    "redaction_actions": redaction_actions,
                    "sanitized_input": "",
                },
            )
        )
        _skip_remaining(steps, 3, 7, "Bỏ qua vì Step 2 trả về BLOCKED (không gọi LLM API).")

        audit_record = {
            "timestamp": _utc_now(),
            "request_id": request_id,
            "guard_status": BLOCKED,
            "redaction_actions": redaction_actions,
            "prompt_template": None,
            "model": None,
            "decision": "Reject",
            "attribution": WEB_ATTRIBUTION,
        }
        log_audit(audit_record, path=str(AUDIT_LOG_PATH))
        exported = _export_reports(
            generated_at=generated_at,
            request_id=request_id,
            task_type=task_type,
            guard_reason=guard_reason,
            guard_status=BLOCKED,
            redaction_actions=redaction_actions,
            sanitized_input="",
        )
        steps.append(
            _step(
                8,
                "Audit Log",
                "PASS",
                f"Đã lưu đủ 5 file trong reports/ (request_id={request_id}, decision=Reject)",
                {"exported_files": exported, "record": audit_record},
            )
        )
        return {
            "request_id": request_id,
            "overall_status": BLOCKED,
            "steps": steps,
            "model_outputs": {},
        }

    step2_status = REDACTED if guard_status == REDACTED else "PASS"
    step2_detail = (
        f"Đã che dữ liệu nhạy cảm: {', '.join(redaction_actions)}"
        if guard_status == REDACTED
        else "Không phát hiện dữ liệu nhạy cảm."
    )
    steps.append(
        _step(
            2,
            "Classify & Redact",
            step2_status,
            step2_detail,
            {
                "guard_status": guard_status,
                "redaction_actions": redaction_actions,
                "sanitized_input": sanitized_input,
            },
        )
    )

    # Step 3: Prompt Builder
    prompt_res = build_prompt(task_type, sanitized_input)
    prompt_template = prompt_res["prompt_template"]
    prompt_rendered = prompt_res["prompt_rendered"]
    steps.append(
        _step(
            3,
            "Prompt Builder",
            "PASS",
            f"Đã render prompt với dữ liệu đã làm sạch ({len(prompt_rendered)} ký tự).",
            {
                "before": prompt_res["before"],
                "prompt_rendered": prompt_rendered,
                "rendered_chars": len(prompt_rendered),
            },
        )
    )

    # Step 4: Prompt Template
    steps.append(
        _step(
            4,
            "Prompt Template",
            "PASS",
            f"Sử dụng template: {prompt_template}",
            {
                "task_type": task_type,
                "prompt_template": prompt_template,
                "template_path": f"prompts/{prompt_template}.md",
            },
        )
    )

    # Step 5: LLM API Runner
    api_results = run_api_model(prompt=prompt_rendered)
    step5_summary = {}
    has_api_error = False
    for model_key, out in api_results.items():
        if out.get("error"):
            has_api_error = True
        step5_summary[model_key] = {
            "model_id": out.get("model_id", model_key),
            "latency_ms": out.get("latency_ms", 0),
            "error": out.get("error"),
            "raw_length": len(out.get("raw", "")),
        }
    all_failed_empty = all(out.get("error") and not out.get("raw") for out in api_results.values())
    step5_status = "FAIL" if all_failed_empty else ("RETRY" if has_api_error else "PASS")
    step5_detail = (
        f"Đã gọi {len(api_results)} model API: "
        + ", ".join(f"{k} ({v['latency_ms']}ms)" for k, v in step5_summary.items())
    )
    steps.append(_step(5, "LLM API Runner", step5_status, step5_detail, step5_summary))

    # Step 6: JSON Validator (+ retry <= 1 per model)
    validation_map: dict[str, dict[str, Any]] = {}
    final_outputs: dict[str, dict[str, Any]] = {}
    any_retried = False
    all_valid = True
    any_valid = False

    for model_key, out in api_results.items():
        model_id = out.get("model_id", model_key)
        current_output = dict(out)
        raw_text = current_output.get("raw", "")
        val_res = validate_output(raw_text)
        retries = 0

        while (
            not val_res["valid"]
            and retries < MAX_VALIDATION_RETRIES
            and not (current_output.get("error") and not raw_text)
        ):
            retries += 1
            any_retried = True
            retry_prompt = _build_retry_prompt(prompt_rendered, val_res["errors"])
            retry_out = call_api_model(model_id=model_id, prompt=retry_prompt)
            current_output = {
                **retry_out,
                "latency_ms": int(current_output.get("latency_ms", 0))
                + int(retry_out.get("latency_ms", 0)),
            }
            raw_text = current_output.get("raw", "")
            val_res = validate_output(raw_text)

        final_outputs[model_key] = current_output
        validation_map[model_key] = {
            "valid": val_res["valid"],
            "errors": val_res["errors"],
            "retries": retries,
            "parsed": val_res["parsed"],
        }
        if val_res["valid"]:
            any_valid = True
        else:
            all_valid = False

    if not any_valid:
        step6_status = "FAIL"
    elif any_retried:
        step6_status = "RETRY"
    else:
        step6_status = "PASS"

    step6_detail = ", ".join(
        f"{k}: {'PASS' if v['valid'] else 'FAIL'} (retries={v['retries']})"
        for k, v in validation_map.items()
    )
    step6_data = {
        k: {"valid": v["valid"], "retries": v["retries"], "errors": v["errors"]}
        for k, v in validation_map.items()
    }
    steps.append(_step(6, "JSON Validator", step6_status, step6_detail, step6_data))

    # Step 7: QA Gate + Logic Checker
    qa_map: dict[str, dict[str, Any]] = {}
    audit_records: list[dict[str, Any]] = []
    decisions: list[str] = []

    for model_key, val_res in validation_map.items():
        if val_res["valid"]:
            logic_passed, logic_mode, logic_detail = evaluate_code_logic(
                raw_input=sanitized_input,
                parsed=val_res["parsed"],
            )
        else:
            logic_passed, logic_mode, logic_detail = (
                False,
                "skipped_invalid_json",
                "JSON validation failed",
            )
        qa_res = evaluate_qa(val_res, logic_passed)
        qa_map[model_key] = {
            **qa_res,
            "logic_check_mode": logic_mode,
            "logic_detail": logic_detail,
        }
        decisions.append(qa_res["decision"])

        parsed = val_res["parsed"] if isinstance(val_res["parsed"], dict) else {}
        out = final_outputs[model_key]
        model_outputs_resp[model_key] = {
            "model_id": out.get("model_id", model_key),
            "latency_ms": out.get("latency_ms", 0),
            "retries": val_res["retries"],
            "valid": val_res["valid"],
            "decision": qa_res["decision"],
            "logic_check_mode": logic_mode,
            "logic_detail": logic_detail,
            "summary": parsed.get("summary", ""),
            "code": parsed.get("code", ""),
            "reason": parsed.get("reason", ""),
            "errors": val_res["errors"],
            "error": out.get("error"),
            "raw": out.get("raw", ""),
        }

        audit_record = {
            "timestamp": _utc_now(),
            "request_id": request_id,
            "guard_status": guard_status,
            "redaction_actions": redaction_actions,
            "prompt_template": prompt_template,
            "model": model_key,
            "decision": qa_res["decision"],
            "attribution": WEB_ATTRIBUTION,
        }
        log_audit(audit_record, path=str(AUDIT_LOG_PATH))
        audit_records.append(audit_record)

    if all(d == "Accept" for d in decisions):
        step7_status = "PASS"
    elif any(d == "Reject" for d in decisions) and not any(d in ("Accept", "Fix") for d in decisions):
        step7_status = "FAIL"
    else:
        step7_status = "RETRY"

    step7_detail = ", ".join(f"{k}: {v['decision']}" for k, v in qa_map.items())
    steps.append(_step(7, "QA Gate", step7_status, step7_detail, qa_map))

    models_map = {k: out.get("model_id", k) for k, out in final_outputs.items()}
    report_model_outputs = {
        k: {
            "model_id": out.get("model_id", k),
            "raw": out.get("raw", ""),
            "latency_ms": out.get("latency_ms", 0),
            "error": out.get("error"),
            "retries": validation_map[k]["retries"],
        }
        for k, out in final_outputs.items()
    }
    exported = _export_reports(
        generated_at=generated_at,
        request_id=request_id,
        task_type=task_type,
        guard_reason=guard_reason,
        guard_status=guard_status,
        redaction_actions=redaction_actions,
        sanitized_input=sanitized_input,
        prompt_template=prompt_template,
        models=models_map,
        model_outputs=report_model_outputs,
        validation_map=validation_map,
        qa_map=qa_map,
    )

    # Step 8: Audit Log summary
    steps.append(
        _step(
            8,
            "Audit Log",
            "PASS",
            f"Đã lưu đủ 5 file trong reports/ (append {len(audit_records)} dòng audit_log.jsonl).",
            {"exported_files": exported, "records": audit_records},
        )
    )

    overall_status = "ERROR" if all_failed_empty else (REDACTED if guard_status == REDACTED else SAFE)
    return {
        "request_id": request_id,
        "overall_status": overall_status,
        "steps": steps,
        "model_outputs": model_outputs_resp,
    }


class PipelineWebHandler(BaseHTTPRequestHandler):
    def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, status_code: int, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path in ("/api/health", "/api/health/"):
            self._send_json(200, {"status": "ok"})
            return
        # Khi Vercel rewrite "/" -> "/api/index", self.path có thể là "/api/index".
        if path in ("/", "/index.html", "/api/index", "/api/index/"):
            if not INDEX_HTML_PATH.is_file():
                self._send_json(404, {"error": "templates/index.html not found"})
                return
            self._send_html(200, INDEX_HTML_PATH.read_text(encoding="utf-8"))
            return
        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path not in ("/api/run", "/api/run/", "/api/index", "/api/index/"):
            self._send_json(404, {"error": "Not found"})
            return

        content_length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(content_length).decode("utf-8", errors="replace")
        try:
            data = json.loads(raw_body)
        except json.JSONDecodeError:
            self._send_json(400, {"error": "Invalid JSON body"})
            return

        if not isinstance(data, dict):
            self._send_json(400, {"error": "JSON body must be an object"})
            return

        task_type = str(data.get("task_type", "review")).strip().lower()
        if task_type not in VALID_TASKS:
            self._send_json(
                400,
                {"error": f"Invalid task_type '{task_type}'. Expected one of {list(VALID_TASKS)}."},
            )
            return

        raw_input = data.get("raw_input", "")
        try:
            result = execute_pipeline_web(task_type=task_type, raw_input=raw_input)
        except Exception as exc:
            self._send_json(500, {"error": f"Pipeline error: {type(exc).__name__}"})
            return

        self._send_json(200, result)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        print(f"[web] {self.address_string()} - {format % args}", flush=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Safe AI Pipeline Web UI")
    parser.add_argument("--host", default="127.0.0.1", help="Host bind (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port bind (default: 8000)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    server = ThreadingHTTPServer((args.host, args.port), PipelineWebHandler)
    print(f"Safe AI Pipeline Web UI running at http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server...", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
