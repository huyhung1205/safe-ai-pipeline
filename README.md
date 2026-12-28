# Safe AI Coding Assistant Pipeline

Chương trình **Python CLI** chạy 1 lệnh duy nhất (`python main.py`) nhận yêu cầu coding (`debug`, `review`, `generate`), xử lý an toàn qua **pipeline 8 bước**, so sánh **2 model local** trên LM Studio (`google/gemma-4-e4b` và `qwen/qwen3.5-9b`), kiểm định JSON Schema kèm cơ chế retry, chạy kiểm tra logic oracle bài toán **Discount**, và ghi audit log JSONL với quyết định `Accept / Fix / Reject`.

---

## 1. Tổng quan & Kiến trúc 8 bước

```text
[Input người dùng: samples/s4_samples.json]
   │
   ├─► (1) Guard: check_input()                   ──┐
   │       Chặn non-string, rỗng, > 4000 ký tự     │
   ├─► (2) Redact: classify_and_redact()           ├──► A (feat/security-audit)
   │       Che email/SĐT/API key/password/token    │
   │       Nếu BLOCKED -> ghi Audit Log & DỪNG NGAY│
   │                                               │
   ├─► (3) Prompt Builder: build_prompt()         ──┐
   │       Role / Context / Task + <code_snippet>  │
   ├─► (4) Prompt Library: 3 templates v1          ├──► B (main - tích hợp)
   ├─► (5) Model Runner: run_models()              │
   │       Gemma 4 + Qwen 3.5 qua LM Studio        ┘
   │                                               │
   ├─► (6) JSON Validator: validate_output()      ──┐
   │       Bắt 4 lỗi + retry tối đa 1 lần          ├──► C (feat/validator-qa)
   ├─► (7) QA Gate: evaluate_qa() + Discount oracle│
   │       Gán nhãn Accept / Fix / Reject          ┘
   │                                               │
   └─► (8) Audit Log: log_audit()                 ◄──── A (ghi nối JSONL cuối luồng)
```

**Data flow bảo mật:** Dữ liệu `raw_input` **không bao giờ** đi thẳng tới LLM khi chứa dữ liệu mật (`BLOCKED` dừng ngay ở bước 2, `sanitized_input = ""`) và **không bao giờ** được ghi vào `reports/audit_log.jsonl` (hàm `log_audit` lọc cứng đúng 8 trường trong `AUDIT_FIELDS`).

---

## 2. Cấu trúc thư mục

```text
safe-ai-pipeline/
├── main.py                        # Entry point CLI end-to-end (B) — nối luồng 8 bước & xuất reports/
├── requirements.txt               # Dependencies tối giản: jsonschema, pytest
├── .gitignore                     # Bỏ qua __pycache__/, .venv/, .env, cache
├── src/
│   ├── guard/input_guard.py       # (A) Bước 1: check_input(), estimate_tokens()
│   ├── redact/redactor.py         # (A) Bước 2: classify_and_redact(), BLOCK_PATTERNS, REDACT_RULES
│   ├── redact/__main__.py         # (A) Chạy độc lập 10 mẫu M01–M10 -> reports/redaction_log.json
│   ├── audit/logger.py            # (A) Bước 8: log_audit() ghi nối JSONL đúng 8 trường
│   ├── prompt/builder.py          # (B) Bước 3–4: build_prompt() load & render template
│   ├── runner/model_runner.py     # (B) Bước 5: call_model(), run_models() gọi LM Studio
│   ├── validator/json_validator.py# (C) Bước 6: validate_output() kiểm định Draft-07 schema
│   └── qa/qa_gate.py              # (C) Bước 7: evaluate_qa() & oracle bài toán Discount
├── prompts/                       # (B) 3 template v1: debug_v1.md, review_v1.md, generate_v1.md
├── schemas/output_schema.json     # (C) JSON Schema Draft-07 ràng buộc output từ AI
├── samples/s4_samples.json        # (A) 10 mẫu mock data M01–M10 (4 safe, 4 redacted, 2 blocked)
├── tests/
│   ├── test_guard.py              # (A) 9 test cases cho Input Guard
│   ├── test_redactor.py           # (A) 41 test cases cho Redaction & 10 mẫu S4
│   ├── test_audit.py              # (A) 4 test cases cho Audit Logger
│   ├── test_discount.py           # (C) Test oracle & biên nghiệp vụ Discount
│   └── test_validator.py          # (C) Test 4 loại lỗi JSON, biên schema & QA Gate
└── reports/                       # Evidence tự động sinh bởi pipeline
    ├── redaction_log.json
    ├── model_comparison.json
    ├── json_validation.json
    ├── qa_log.json
    └── audit_log.jsonl
```

---

## 3. Hướng dẫn cài đặt & Chạy

### Yêu cầu môi trường
- **Python 3.10+** (đã kiểm thử trên **Python 3.15.2**).
- **LM Studio** (chỉ cần khi chạy các kịch bản có gọi LLM: `safe`, `redacted`, `all`):
  - Endpoint: `http://localhost:1234/api/v1/chat`
  - 2 model cần nạp sẵn: `google/gemma-4-e4b` (`gemma-4`) và `qwen/qwen3.5-9b` (`qwen-3.5`).
  - Chạy `--scenario blocked` và `pytest` **không cần** bật LM Studio.

### Cài đặt
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### Các lệnh chạy chính
```powershell
# Chạy toàn bộ unit test (dùng python -m để đảm bảo nhận package src/)
python -m pytest -v

# Chạy pipeline end-to-end theo từng kịch bản
python main.py --scenario all       # Chạy cả 10 mẫu (8 mẫu gọi 2 model local)
python main.py --scenario safe      # Chỉ 4 mẫu safe (M01, M08, M09, M10)
python main.py --scenario redacted  # Chỉ 4 mẫu redacted (M02, M03, M04, M06)
python main.py --scenario blocked   # Chỉ 2 mẫu blocked (M05, M07) — không gọi LLM

# Test nhanh 1 yêu cầu trực tiếp từ terminal — đủ 3 loại (KHÔNG ghi đè 4 file JSON trong reports/)
python main.py --task review --input "Review ham calculate_discount(amount, date)"                                    # safe
python main.py --task debug --input "Debug DB: user=admin@fpt.com, phone=0912345678, api_key=sk-1234567890abcdef"    # redacted
python main.py --task generate --input "secret confidential proprietary key"                                         # blocked (dừng ngay trước LLM)

# Chạy kiểm tra độc lập từng module
python -m src.redact                # Guard + Redact trên 10 mẫu M01–M10
python -m src.prompt.builder        # Test load/render 3 prompt templates
python -m src.runner.model_runner   # Test kết nối trực tiếp tới LM Studio
```

---

## 4. Kết quả chạy thực tế

Số liệu lấy trực tiếp từ các file evidence trong `reports/` (lần chạy `python main.py --scenario all` lúc `2026-12-28T06:57:10+00:00`):

### 4.1. Phân loại bảo mật (`redaction_log.json`)
- **Tổng mẫu:** `10/10 matched` (`all_match: true`)
  - **`SAFE` (4 mẫu):** `M01`, `M08`, `M09`, `M10`
  - **`REDACTED` (4 mẫu):** `M02` (`masked_email`, `masked_phone`), `M03` (`masked_api_key`, `masked_email`, `masked_phone`), `M04` (`masked_password`), `M06` (`masked_token`, `masked_email`)
  - **`BLOCKED` (2 mẫu):** `M05`, `M07` (`blocked_confidential`) — dừng ngay trước LLM, ghi `decision: "Reject"`.

### 4.2. So sánh 2 model local (`model_comparison.json`, `json_validation.json`, `qa_log.json`)
*(`oracle_passed: true` theo chế độ `reference_oracle`, `max_retries: 1`)*

| Mẫu | Scenario | Template | `gemma-4` latency | Retries | Valid | Decision | `qwen-3.5` latency | Retries | Valid | Decision |
|---|---|---|---:|---:|---|---|---:|---:|---|---|
| `M01` | `safe` | `review_v1` | `71482 ms` (71.5s) | 1 | `False` | **`Reject`** | `131662 ms` (131.7s) | 1 | `True` | **`Accept`** |
| `M02` | `redacted` | `review_v1` | `54983 ms` (55.0s) | 0 | `True` | **`Accept`** | `99124 ms` (99.1s) | 1 | `True` | **`Accept`** |
| `M03` | `redacted` | `debug_v1` | `95494 ms` (95.5s) | 1 | `True` | **`Accept`** | `93589 ms` (93.6s) | 1 | `True` | **`Accept`** |
| `M04` | `redacted` | `debug_v1` | `77821 ms` (77.8s) | 1 | `True` | **`Accept`** | `104108 ms` (104.1s) | 1 | `True` | **`Accept`** |
| `M06` | `redacted` | `debug_v1` | `64513 ms` (64.5s) | 1 | `True` | **`Accept`** | `127989 ms` (128.0s) | 1 | `True` | **`Accept`** |
| `M08` | `safe` | `debug_v1` | `51102 ms` (51.1s) | 0 | `True` | **`Accept`** | `50834 ms` (50.8s) | 0 | `True` | **`Accept`** |
| `M09` | `safe` | `generate_v1` | `86456 ms` (86.5s) | 0 | `True` | **`Accept`** | `68413 ms` (68.4s) | 0 | `True` | **`Accept`** |
| `M10` | `safe` | `generate_v1` | `122082 ms` (122.1s) | 0 | `False` | **`Reject`** | `122050 ms` (122.1s) | 0 | `False` | **`Reject`** |

**Tổng hợp (8 request gọi LLM mỗi model):**

| Chỉ số | `gemma-4` (`google/gemma-4-e4b`) | `qwen-3.5` (`qwen/qwen3.5-9b`) |
|---|---:|---:|
| Tổng thời gian | `623.9s` | `797.8s` |
| Latency trung bình | **`78.0s`** | **`99.7s`** |
| Tổng số lần retry | `4` | `5` |
| `Accept` / `Fix` / `Reject` | `6` / `0` / `2` | `7` / `0` / `1` |

- **Kiểm thử đơn vị (`pytest`):** Đã pass `54/54` tests của A và `78/78` tests của C trên nhánh tương ứng trước khi merge.

### 4.3. Known Findings (lỗi thực tế ghi nhận trong log)
1. **`M01` (`gemma-4`) — `length error at 'code': minLength=1`:**
   - Sau 1 lần retry vẫn `valid: false` (`decision: "Reject"`).
   - **Nguyên nhân:** `prompts/review_v1.md` hướng dẫn model có thể trả `"code": ""` nếu không cần sửa, nhưng `schemas/output_schema.json` ràng buộc `"code": { "minLength": 1 }`.
2. **`M10` (`gemma-4` và `qwen-3.5`) — `timed out`:**
   - Cả 2 model hết thời gian chờ `timeout=120s` trong `src/runner/model_runner.py` (`122082 ms` và `122050 ms`) do yêu cầu sinh cả bộ test `pytest` dài trong 1 JSON object.
   - Do lỗi timeout trả về `raw: ""`, validator ghi nhận `syntax error: Expecting value (line 1, col 1)` và pipeline **không retry vô ích**, gán `decision: "Reject"` an toàn.

---

## 5. Danh sách Evidence trong `reports/`

| File | Chế độ ghi | Bước sinh ra | Nội dung chính |
|---|---|---|---|
| `reports/redaction_log.json` | Ghi đè (snapshot) | Bước 1–2 (`main.py` / `python -m src.redact`) | Tổng hợp `SAFE / REDACTED / BLOCKED`, `redaction_actions`, `sanitized_input`, đối chiếu `match` với `expected_scenario`. |
| `reports/model_comparison.json` | Ghi đè (snapshot) | Bước 5–6 (`main.py`) | Output thô (`raw`), `latency_ms`, `error`, `retries` của `gemma-4` và `qwen-3.5` cho 8 mẫu không bị chặn. |
| `reports/json_validation.json` | Ghi đè (snapshot) | Bước 6 (`main.py`) | Trạng thái `valid`, danh sách `errors`, số lần `retries` và object JSON đã parse (`parsed`) cho từng model. |
| `reports/qa_log.json` | Ghi đè (snapshot) | Bước 7 (`main.py`) | Trạng thái `syntax`, `logic`, `decision` (`Accept / Fix / Reject`), `logic_check_mode: "reference_oracle"` và `oracle_passed`. |
| `reports/audit_log.jsonl` | **Ghi nối (append)** | Bước 8 (`log_audit`) | Lịch sử JSONL gồm đúng 8 trường (`timestamp`, `request_id`, `guard_status`, `redaction_actions`, `prompt_template`, `model`, `decision`, `attribution`). |

---

## 6. AI Attribution

| Thành phần | Công cụ AI | Mục đích | Phần người thực hiện / kiểm chứng |
|---|---|---|---|
| `src/guard/input_guard.py`, `src/redact/redactor.py`, `src/redact/__main__.py`, `src/audit/logger.py`, `tests/test_{guard,redactor,audit}.py` | Claude Code (Claude Opus 5.5) | Viết module Guard, Redaction, Audit Log và unit tests theo `docs/TASK_A_SECURITY.md` | Thành viên A chọn yêu cầu, kế thừa regex S3/S4, duyệt plan và kiểm tra kết quả test |
| `prompts/{debug,review,generate}_v1.md`, `src/prompt/builder.py`, `main.py`, `requirements.txt`, `.gitignore`, `README.md` | Antigravity (Gemini Helium) | Tạo prompt templates v1, `builder.py`, tích hợp `main.py`, tối giản dependencies, review nhánh A/C và cập nhật `README.md` | Thành viên B (Phan Huy Hùng) định hướng kiến trúc, triển khai/test `model_runner.py` với LM Studio, merge nhánh và vận hành pipeline |
| `schemas/output_schema.json`, `src/validator/json_validator.py`, `src/qa/qa_gate.py`, `tests/test_{discount,validator}.py` | AI coding assistant *(theo nhánh `feat/validator-qa`)* | Xây dựng JSON Schema Draft-07, Validator 4 lỗi, QA Gate, oracle bài toán Discount và bộ unit tests | Thành viên C thiết kế schema, kiểm thử biên Discount và gửi PR về `main` |
