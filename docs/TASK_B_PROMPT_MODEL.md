# TASK B — Prompt Library, 2-Model Runner & Tích hợp

- **Người phụ trách:** Phan Huy Hùng
- **Branch Git:** `main`
- **Model local có sẵn trên máy:** `google/gemma-4-e4b` và `qwen/qwen3.5-9b` (LM Studio endpoint `http://localhost:1234/v1/chat/completions`).
- **Tái sử dụng:** Session 2 (so sánh 2 model), Session 7 (Role/Context/Task + delimiters), Session 8 (3 mẫu chuẩn hóa biến).

## Vị trí trong pipeline
Bạn giữ **lõi AI** (Steps 3–5) và là người ghép nối 3 nhánh thành **1 lệnh CLI** chạy trọn vẹn 3 kịch bản (`safe`, `redacted`, `blocked`).

## Files cần tạo / sửa

### 1. `prompts/debug_v1.md`, `prompts/review_v1.md`, `prompts/generate_v1.md`
- 3 versioned templates có cấu trúc `Role / Context / Task` kèm delimiters `<code_snippet>...</code_snippet>`, ép đầu ra **JSON thuần** khớp schema của C.

### 2. `src/prompt/builder.py`
- Hàm bắt buộc: `build_prompt(template_name: str, sanitized_input: str) -> dict`
- Trả về `{"prompt_template": template_name, "before": sanitized_input, "prompt_rendered": "..."}`.

### 3. `src/runner/model_runner.py`
- Hàm bắt buộc: `run_models(prompt: str) -> dict`
- Gọi `google/gemma-4-e4b` và `qwen/qwen3.5-9b`, đo `latency_ms` và trả về:
  ```python
  {
    "gemma-4": {"raw": "...", "latency_ms": 0},
    "qwen-3.5": {"raw": "...", "latency_ms": 0}
  }
  ```

### 4. `main.py` *(sau khi merge A và C)*
- Nhận tham số CLI `--scenario` (`safe | redacted | blocked | all`, mặc định `all`).
- Đọc dữ liệu từ `samples/s4_samples.json` (dùng `sample["raw_input"]`, lọc theo `sample["scenario"]`, chọn template theo `sample["task_type"]`).
- Nối luồng: `A.check_input` -> `A.classify_and_redact` *(nếu `BLOCKED` -> ghi `A.log_audit` và dừng ngay)* -> `B.build_prompt` -> `B.run_models` -> `C.validate_output` *(retry giới hạn)* -> `C.evaluate_qa` -> `A.log_audit`.
- Tự động xuất evidence vào `reports/` (`model_comparison.json`, `redaction_log.json`, `qa_log.json`, `json_validation.json`).

## Tiêu chí nghiệm thu (Definition of Done)
- [ ] Có ≥ 3 template có phiên bản trong `prompts/`.
- [ ] `run_models()` trả về phản hồi + `latency_ms` của cả `gemma-4` và `qwen-3.5`.
- [ ] Chạy 1 lệnh `python main.py` (hoặc `python main.py --scenario all`) hoàn thành trọn vẹn 3 kịch bản `safe / redacted / blocked`.
- [ ] `README.md` có hướng dẫn setup, kiến trúc, cách chạy test và bảng Attribution.