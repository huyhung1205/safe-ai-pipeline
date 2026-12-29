"""Entry point chạy pipeline Safe AI end-to-end (Task B - Integration).

Luồng 8 bước:
  1. Guard (A): check_input(raw_input)
  2. Redact (A): classify_and_redact(raw_input) -> BLOCKED thì dừng ngay, không gọi LLM
  3–4. Prompt Builder (B): build_prompt(task_type, sanitized_input)
  5. Model Runner (API): run_api_model(prompt_rendered) -> OpenAI-compatible Cloud LLM API
  6. JSON Validator (C): validate_output(raw_text) + retry tối đa 1 lần nếu lỗi JSON
  7. QA Gate (C): evaluate_qa(validation_result, logic_passed) -> Accept / Fix / Reject
  8. Audit Log (A): log_audit(record) -> reports/audit_log.jsonl

Xuất báo cáo tự động vào reports/:
  - reports/redaction_log.json
  - reports/model_comparison.json
  - reports/json_validation.json
  - reports/qa_log.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.audit.logger import log_audit
from src.guard.input_guard import check_input
from src.prompt.builder import build_prompt
from src.qa.logic_checker import evaluate_code_logic
from src.qa.qa_gate import evaluate_qa
from src.redact.redactor import BLOCKED, classify_and_redact
from src.runner.api_runner import call_api_model, get_api_config
from src.validator.json_validator import validate_output

SAMPLES_PATH = Path("samples/s4_samples.json")
REPORTS_DIR = Path("reports")
AUDIT_LOG_PATH = REPORTS_DIR / "audit_log.jsonl"
MAX_VALIDATION_RETRIES = 1

DEFAULT_ATTRIBUTION = {
    "tool": "Safe AI Pipeline (Cloud LLM API)",
    "purpose": "End-to-end coding assistant pipeline with guard, redaction, schema validation and QA gate",
    "ai_part": "Generated model response via OpenAI-compatible API runner",
    "human_part": "Pipeline architecture, security review, QA integration and final verification",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _preview(text: str, limit: int = 160) -> str:
    """Rút gọn text đã làm sạch trên 1 dòng để hiển thị an toàn trên terminal."""
    one_line = " ".join(text.split())
    if len(one_line) <= limit:
        return one_line
    return f"{one_line[: limit - 3]}..."


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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


def _validate_with_retry(
    short_name: str,
    model_id: str,
    prompt_rendered: str,
    model_output: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], int]:
    """Validate output của 1 model API; retry tối đa MAX_VALIDATION_RETRIES lần nếu lỗi JSON."""
    current_output = dict(model_output)
    raw_text = current_output.get("raw", "")
    validation = validate_output(raw_text)
    retries = 0

    # Chỉ retry khi model thực sự phản hồi (không retry nếu thiếu key / lỗi kết nối / HTTP và raw rỗng)
    while (
        not validation["valid"]
        and retries < MAX_VALIDATION_RETRIES
        and not (current_output.get("error") and not raw_text)
    ):
        retries += 1
        print(
            f"  [Step 6] JSON Validator   : FAIL ({len(validation['errors'])} errors): "
            f"{validation['errors']} -> retrying ({retries}/{MAX_VALIDATION_RETRIES})...",
            flush=True,
        )
        retry_prompt = _build_retry_prompt(prompt_rendered, validation["errors"])
        retry_output = call_api_model(model_id=model_id, prompt=retry_prompt)
        total_latency = int(current_output.get("latency_ms", 0)) + int(
            retry_output.get("latency_ms", 0)
        )
        current_output = {
            **retry_output,
            "latency_ms": total_latency,
        }
        raw_text = current_output.get("raw", "")
        validation = validate_output(raw_text)

    validation_with_retries = {
        "valid": validation["valid"],
        "errors": validation["errors"],
        "retries": retries,
        "parsed": validation["parsed"],
    }
    return current_output, validation_with_retries, retries


def run_pipeline(
    scenario: str = "all",
    custom_input: str | None = None,
    custom_task: str = "review",
) -> dict[str, Any]:
    is_custom = custom_input is not None
    if is_custom:
        samples: list[dict[str, Any]] = [
            {
                "id": "CLI-01",
                "scenario": "custom",
                "task_type": custom_task,
                "raw_input": custom_input,
            }
        ]
    else:
        samples = json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))
        if scenario != "all":
            samples = [s for s in samples if s["scenario"] == scenario]

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    generated_at = _utc_now()

    redaction_results: list[dict[str, Any]] = []
    prepared_samples: list[dict[str, Any]] = []
    model_comparison_results: list[dict[str, Any]] = []
    validation_results: list[dict[str, Any]] = []
    qa_results: list[dict[str, Any]] = []

    for idx, sample in enumerate(samples, start=1):
        request_id = sample.get("id", f"REQ-{idx:03d}")
        sample_scenario = sample["scenario"]
        task_type = sample["task_type"]
        raw_input = sample["raw_input"]

        print(f"[{idx}/{len(samples)}] {request_id} (scenario={sample_scenario}, task={task_type})", flush=True)

        # Step 1: Input Guard (A)
        ok, guard_reason = check_input(raw_input)
        raw_len = len(raw_input) if isinstance(raw_input, str) else 0
        if not ok:
            print(f"  [Step 1] Input Guard      : FAIL ({guard_reason}, {raw_len} chars)", flush=True)
            actions = [f"guard:{guard_reason}"]
            redaction_results.append({
                "id": request_id,
                "task_type": task_type,
                "expected_scenario": sample_scenario,
                "guard_check": guard_reason,
                "guard_status": BLOCKED,
                "redaction_actions": actions,
                "sanitized_input": "",
                "match": sample_scenario == "blocked",
            })
            log_audit(
                {
                    "timestamp": _utc_now(),
                    "request_id": request_id,
                    "guard_status": BLOCKED,
                    "redaction_actions": actions,
                    "prompt_template": None,
                    "model": None,
                    "decision": "Reject",
                    "attribution": DEFAULT_ATTRIBUTION,
                },
                path=str(AUDIT_LOG_PATH),
            )
            print(
                f"  [Step 8] Audit Log        : APPENDED -> {AUDIT_LOG_PATH.as_posix()} "
                f"(request_id={request_id}, model=None, decision=Reject)",
                flush=True,
            )
            continue
        print(f"  [Step 1] Input Guard      : PASS ({guard_reason}, {raw_len} chars)", flush=True)

        # Step 2: Classify & Redact (A)
        redact_res = classify_and_redact(raw_input)
        guard_status = redact_res["guard_status"]
        sanitized_input = redact_res["sanitized_input"]
        redaction_actions = redact_res["redaction_actions"]

        redaction_results.append({
            "id": request_id,
            "task_type": task_type,
            "expected_scenario": sample_scenario,
            "guard_check": guard_reason,
            "guard_status": guard_status,
            "redaction_actions": redaction_actions,
            "sanitized_input": sanitized_input,
            "match": guard_status == sample_scenario.upper(),
        })

        if guard_status == BLOCKED:
            print(
                f"  [Step 2] Safety Check     : BLOCKED -> actions={redaction_actions} "
                "(dừng ngay, KHÔNG gọi LLM)",
                flush=True,
            )
            log_audit(
                {
                    "timestamp": _utc_now(),
                    "request_id": request_id,
                    "guard_status": BLOCKED,
                    "redaction_actions": redaction_actions,
                    "prompt_template": None,
                    "model": None,
                    "decision": "Reject",
                    "attribution": DEFAULT_ATTRIBUTION,
                },
                path=str(AUDIT_LOG_PATH),
            )
            print(
                f"  [Step 8] Audit Log        : APPENDED -> {AUDIT_LOG_PATH.as_posix()} "
                f"(request_id={request_id}, model=None, decision=Reject)",
                flush=True,
            )
            continue

        if guard_status == "REDACTED":
            print(
                f"  [Step 2] Safety Check     : REDACTED -> actions={redaction_actions}",
                flush=True,
            )
            print(
                f"           Sanitized preview: {_preview(sanitized_input)}",
                flush=True,
            )
        else:
            print(
                "  [Step 2] Safety Check     : SAFE (không phát hiện dữ liệu nhạy cảm)",
                flush=True,
            )

        # Steps 3–4: Prompt Builder (B) — chuẩn bị sẵn để chạy gom theo từng model
        prompt_res = build_prompt(task_type, sanitized_input)
        prepared_samples.append({
            "request_id": request_id,
            "scenario": sample_scenario,
            "task_type": task_type,
            "guard_status": guard_status,
            "redaction_actions": redaction_actions,
            "sanitized_input": sanitized_input,
            "prompt_template": prompt_res["prompt_template"],
            "prompt_rendered": prompt_res["prompt_rendered"],
        })
        print(
            f"  [Step 3–4] Prompt Builder : template={prompt_res['prompt_template']} "
            f"(rendered={len(prompt_res['prompt_rendered'])} chars)",
            flush=True,
        )

    # Steps 5–8: Chạy hết mọi prompt cho từng model API (kèm retry ngay tại chỗ).
    per_sample_outputs: dict[str, dict[str, Any]] = {
        item["request_id"]: {} for item in prepared_samples
    }
    per_sample_validation: dict[str, dict[str, Any]] = {
        item["request_id"]: {} for item in prepared_samples
    }
    per_sample_qa: dict[str, dict[str, Any]] = {
        item["request_id"]: {} for item in prepared_samples
    }

    _, _, active_models = get_api_config()

    if prepared_samples:
        for short_name, model_id in active_models.items():
            print(
                f"\n=== Model pass: {short_name} ({model_id}) — {len(prepared_samples)} prompt(s) ===",
                flush=True,
            )
            for item in prepared_samples:
                request_id = item["request_id"]
                guard_status = item["guard_status"]
                redaction_actions = item["redaction_actions"]
                sanitized_input = item["sanitized_input"]
                prompt_template = item["prompt_template"]
                prompt_rendered = item["prompt_rendered"]

                # Step 5: Model Runner (API)
                raw_out = call_api_model(model_id=model_id, prompt=prompt_rendered)
                print(
                    f"  [Step 5] Model Runner     : {short_name} ({raw_out.get('latency_ms', 0)}ms, "
                    f"error={raw_out.get('error')})",
                    flush=True,
                )

                # Step 6: JSON Validator (C) + retry <= 1
                final_output, val_res, retries = _validate_with_retry(
                    short_name=short_name,
                    model_id=model_id,
                    prompt_rendered=prompt_rendered,
                    model_output=raw_out,
                )
                if val_res["valid"]:
                    print(f"  [Step 6] JSON Validator   : PASS (retries={retries})", flush=True)
                else:
                    print(
                        f"  [Step 6] JSON Validator   : FAIL (retries={retries}, errors={val_res['errors']})",
                        flush=True,
                    )
                per_sample_outputs[request_id][short_name] = {
                    "model_id": final_output.get("model_id", model_id),
                    "raw": final_output.get("raw", ""),
                    "latency_ms": final_output.get("latency_ms", 0),
                    "error": final_output.get("error"),
                    "retries": retries,
                }
                per_sample_validation[request_id][short_name] = val_res

                # Step 7: QA Gate (C) — kiểm tra logic thực tế của code AI trước khi gọi evaluate_qa()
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
                per_sample_qa[request_id][short_name] = {
                    **qa_res,
                    "logic_check_mode": logic_mode,
                    "logic_detail": logic_detail,
                }
                print(
                    f"  [Step 7] QA & Logic Gate  : syntax={qa_res['syntax']} | "
                    f"logic={qa_res['logic']} ({logic_mode}: {logic_detail}) | "
                    f"decision={qa_res['decision']}",
                    flush=True,
                )

                # Step 8: Audit Log (A)
                log_audit(
                    {
                        "timestamp": _utc_now(),
                        "request_id": request_id,
                        "guard_status": guard_status,
                        "redaction_actions": redaction_actions,
                        "prompt_template": prompt_template,
                        "model": short_name,
                        "decision": qa_res["decision"],
                        "attribution": DEFAULT_ATTRIBUTION,
                    },
                    path=str(AUDIT_LOG_PATH),
                )
                print(
                    f"  [Step 8] Audit Log        : APPENDED -> {AUDIT_LOG_PATH.as_posix()} "
                    f"(request_id={request_id}, model={short_name}, decision={qa_res['decision']})",
                    flush=True,
                )
                if is_custom:
                    print(f"\n=== [{short_name}] Summary ===", flush=True)
                    print(f"  guard_status : {guard_status}", flush=True)
                    print(f"  valid        : {val_res['valid']}", flush=True)
                    print(f"  logic_check  : {logic_mode} ({logic_detail})", flush=True)
                    print(f"  decision     : {qa_res['decision']}", flush=True)
                    print(f"  latency_ms   : {final_output.get('latency_ms', 0)}", flush=True)
                    if final_output.get("error"):
                        print(f"  error        : {final_output['error']}", flush=True)
                    if val_res["valid"] and isinstance(val_res["parsed"], dict):
                        parsed = val_res["parsed"]
                        print(f"  summary      : {parsed.get('summary', '')}", flush=True)
                        print(f"  code         : {parsed.get('code', '')}", flush=True)
                        print(f"  reason       : {parsed.get('reason', '')}", flush=True)
                    else:
                        print(f"  errors       : {val_res['errors']}", flush=True)

    for item in prepared_samples:
        request_id = item["request_id"]
        model_comparison_results.append({
            "request_id": request_id,
            "scenario": item["scenario"],
            "task_type": item["task_type"],
            "guard_status": item["guard_status"],
            "prompt_template": item["prompt_template"],
            "model_outputs": per_sample_outputs[request_id],
        })
        validation_results.append({
            "request_id": request_id,
            "scenario": item["scenario"],
            "prompt_template": item["prompt_template"],
            "results": per_sample_validation[request_id],
        })
        qa_results.append({
            "request_id": request_id,
            "scenario": item["scenario"],
            "prompt_template": item["prompt_template"],
            "results": per_sample_qa[request_id],
        })

    # Export 4 JSON evidence files into reports/
    by_status: dict[str, int] = {}
    for item in redaction_results:
        status = item["guard_status"]
        by_status[status] = by_status.get(status, 0) + 1

    redaction_report = {
        "generated_at": generated_at,
        "generated_by": (
            f"python main.py --task {custom_task} --input <cli>"
            if is_custom
            else f"python main.py --scenario {scenario}"
        ),
        "source": "cli:--input" if is_custom else str(SAMPLES_PATH).replace("\\", "/"),
        "summary": {
            "total": len(redaction_results),
            "by_status": by_status,
            "matched": sum(1 for r in redaction_results if r["match"]),
            "all_match": all(r["match"] for r in redaction_results),
        },
        "results": redaction_results,
    }
    model_comparison_report = {
        "generated_at": generated_at,
        "generated_by": (
            f"python main.py --task {custom_task} --input <cli>"
            if is_custom
            else f"python main.py --scenario {scenario}"
        ),
        "models": active_models,
        "total_llm_requests": len(model_comparison_results),
        "results": model_comparison_results,
    }
    validation_report = {
        "generated_at": generated_at,
        "generated_by": (
            f"python main.py --task {custom_task} --input <cli>"
            if is_custom
            else f"python main.py --scenario {scenario}"
        ),
        "max_retries": MAX_VALIDATION_RETRIES,
        "results": validation_results,
    }
    qa_report = {
        "generated_at": generated_at,
        "generated_by": (
            f"python main.py --task {custom_task} --input <cli>"
            if is_custom
            else f"python main.py --scenario {scenario}"
        ),
        "logic_check_engine": "src.qa.logic_checker",
        "results": qa_results,
    }

    _write_json(REPORTS_DIR / "redaction_log.json", redaction_report)
    _write_json(REPORTS_DIR / "model_comparison.json", model_comparison_report)
    _write_json(REPORTS_DIR / "json_validation.json", validation_report)
    _write_json(REPORTS_DIR / "qa_log.json", qa_report)

    print(
        f"\nDone! Reports exported to {REPORTS_DIR}/ "
        f"(samples={len(samples)}, llm_requests={len(model_comparison_results)})",
        flush=True,
    )
    return {
        "redaction": redaction_report,
        "model_comparison": model_comparison_report,
        "validation": validation_report,
        "qa": qa_report,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Safe AI Coding Assistant Pipeline CLI")
    parser.add_argument(
        "--scenario",
        choices=["safe", "redacted", "blocked", "all"],
        default="all",
        help="Chọn kịch bản cần chạy (mặc định: all).",
    )
    parser.add_argument(
        "--input",
        default=None,
        help="Chuỗi yêu cầu hoặc đoạn code ngắn nhập trực tiếp từ terminal.",
    )
    parser.add_argument(
        "--task",
        choices=["debug", "review", "generate"],
        default="review",
        help="Loại tác vụ khi dùng --input (mặc định: review).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    run_pipeline(
        scenario=args.scenario,
        custom_input=args.input,
        custom_task=args.task,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
