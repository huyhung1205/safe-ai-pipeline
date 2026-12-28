# Safe AI Pipeline

Chương trình **Python CLI** xử lý yêu cầu coding (`debug`, `review`, `generate`) an toàn qua pipeline 8 bước, so sánh **2 model local** trên LM Studio (`google/gemma-4-e4b` và `qwen/qwen3.5-9b`), kiểm định đầu ra bằng JSON Schema, kiểm tra logic bài toán **Discount**, và ghi audit log JSONL với quyết định `Accept / Fix / Reject`.

## 1. Kiến trúc 8 bước & Phân vai

```text
safe-ai-pipeline/
├── main.py                  # Entry point CLI end-to-end (B tích hợp sau khi merge C)
├── requirements.txt         # jsonschema, pytest
├── src/
│   ├── guard/               # A: input_guard.py (S1)
│   ├── redact/              # A: redactor.py, __main__.py (S3, S4)
│   ├── audit/               # A: logger.py (S3)
│   ├── prompt/              # B: builder.py (S7, S8)
│   ├── runner/              # B: model_runner.py (S2 - Gemma 4 & Qwen 3.5)
│   ├── validator/           # C: json_validator.py (S9) [Chờ merge]
│   └── qa/                  # C: qa_gate.py (S5, S6) [Chờ merge]
├── prompts/                 # B: debug_v1.md, review_v1.md, generate_v1.md
├── schemas/                 # C: output_schema.json [Chờ merge]
├── samples/                 # A: s4_samples.json (10 mẫu M01–M10)
├── tests/                   # test_guard.py, test_redactor.py, test_audit.py,
│                            # test_discount.py, test_validator.py
├── reports/                 # Tự động sinh bởi pipeline / module
└── README.md
```

## 3. Hướng dẫn setup

Yêu cầu: Python 3.10+ (đã kiểm thử trên Python 3.15.2) và LM Studio đang bật tại `http://localhost:1234` với 2 model `google/gemma-4-e4b` và `qwen/qwen3.5-9b` (chỉ cần cho bước gọi model của B).

```powershell
# Tạo và kích hoạt virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Cài các thư viện cần thiết (jsonschema, pytest)
python -m pip install -r requirements.txt
```

## 4. Cách chạy test & module

```powershell
# Chạy toàn bộ unit test (pytest)
python -m pytest -v

# Chạy Guard + Redact qua 10 mẫu M01–M10 và xuất reports/redaction_log.json
python -m src.redact

# Kiểm tra Prompt Library & Prompt Builder
python -m src.prompt.builder

# Test riêng Model Runner (cần LM Studio đang chạy)
python -m src.runner.model_runner

# Chạy pipeline end-to-end (sau khi tích hợp xong main.py)
python main.py --scenario all
```

## 5. AI Attribution

| Thành phần | Công cụ AI | Mục đích | Phần người thực hiện |
|---|---|---|---|
| `src/guard/input_guard.py`, `src/redact/redactor.py`, `src/redact/__main__.py`, `src/audit/logger.py`, `tests/test_{guard,redactor,audit}.py` | Claude Code (Claude Opus 5.5) | Viết module bảo mật, redaction, audit log và unit tests theo `docs/TASK_A_SECURITY.md` | Thành viên A chọn yêu cầu, duyệt plan, cung cấp regex kế thừa S3/S4 và kiểm tra kết quả test |
| `prompts/{debug,review,generate}_v1.md`, `src/prompt/builder.py`, `requirements.txt`, `.gitignore`, `README.md` | Antigravity (Gemini Helium) | Tạo prompt templates v1, `builder.py`, tối giản dependencies, tài liệu hóa dự án và review nhánh `feat/security-audit` | Thành viên B (Phan Huy Hùng) định hướng yêu cầu, test `model_runner.py` với LM Studio, review và tích hợp nhánh |
| `schemas/output_schema.json`, `src/validator/`, `src/qa/`, `tests/test_{discount,validator}.py` | *(Cập nhật sau khi nhánh C merge)* | JSON Schema Validator, Discount Oracle & QA Gate | Thành viên C |
