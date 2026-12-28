# TASK A — Input Guard, Redaction & Audit Log

- **Người phụ trách:** Lê Phước Trung
- **Branch Git:** `feat/security-audit`
- **Không cần cài model local.** Làm thuần Python + Regex + JSONL.
- **Tái sử dụng:** Bài tập Session 1 (Guard), Session 3 (`mask_sensitive_info` & Attribution), Session 4 (10 mẫu `M01`–`M10`).

## Vị trí trong pipeline
Bạn giữ **cổng vào** (Steps 1–2: chặn/che dữ liệu trước khi lọt tới LLM) và **sổ ghi chép** (Step 8: lưu toàn bộ lịch sử chạy ở cuối luồng).

## Files cần tạo / sửa

### 1. `samples/s4_samples.json`
Gom **10 mẫu dữ liệu giả (`M01`–`M10`)** từ Session 4. File là một **mảng JSON (array)** gồm đúng 10 object, mỗi object bắt buộc có đủ 4 key (không đổi tên key):

| Key | Kiểu | Bắt buộc | Giá trị cho phép / Ghi chú |
|---|---|---|---|
| `id` | `string` | Có | `"M01"` đến `"M10"` |
| `scenario` | `string` | Có | Chỉ 1 trong 3 giá trị: `"safe"`, `"redacted"`, `"blocked"` |
| `task_type` | `string` | Có | Chỉ 1 trong 3 giá trị: `"debug"`, `"review"`, `"generate"` (khớp với tên template prompt `prompts/<task_type>_v1.md`) |
| `raw_input` | `string` | Có | Nội dung prompt / đoạn code mẫu đưa vào pipeline (chỉ dùng mock data) |

**Ví dụ mẫu chuẩn:**
```json
[
  {
    "id": "M01",
    "scenario": "safe",
    "task_type": "review",
    "raw_input": "Review hàm calculate_discount(amount, date) kiểm tra biên 1tr, 5tr, 10tr, ngày lễ và cap 18%."
  },
  {
    "id": "M03",
    "scenario": "redacted",
    "task_type": "debug",
    "raw_input": "Debug lỗi kết nối DB với user=admin@fpt.com, phone=0912345678, api_key=sk-1234567890abcdef"
  },
  {
    "id": "M05",
    "scenario": "blocked",
    "task_type": "generate",
    "raw_input": "CONFIDENTIAL: Tối ưu thuật toán định giá nội bộ độc quyền của công ty ABC..."
  }
]
```

### 2. `src/guard/input_guard.py`
- Hàm bắt buộc: `check_input(raw_input: str) -> tuple[bool, str]`
- Chặn input rỗng hoặc vượt quá độ dài tối đa (ví dụ > 4000 ký tự). Trả `(True, "OK")` nếu hợp lệ, `(False, "<lý do>")` nếu không.

### 3. `src/redact/redactor.py`
- Hàm bắt buộc: `classify_and_redact(raw_input: str) -> dict`
- Che thông tin nhạy cảm bằng `[REDACTED_*]` (email, SĐT, API key, token, password).
- Nếu là dữ liệu `Confidential / Proprietary IP` (ví dụ `M05`) -> gán `guard_status = "BLOCKED"`.
- Output đúng format:
  ```python
  {
    "guard_status": "SAFE | REDACTED | BLOCKED",
    "sanitized_input": "...",
    "redaction_actions": ["masked_email", "masked_api_key"]
  }
  ```

### 4. `src/audit/logger.py`
- Hàm bắt buộc: `log_audit(record: dict, path: str = "reports/audit_log.jsonl") -> None`
- Ghi nối (append) từng lần chạy dạng JSONL gồm: `timestamp`, `request_id`, `guard_status`, `redaction_actions`, `prompt_template`, `model`, `decision`, `attribution`.

## Tiêu chí nghiệm thu (Definition of Done)
- [ ] Có đủ 4 file đúng đường dẫn và đúng chữ ký hàm.
- [ ] `samples/s4_samples.json` có đủ 10 mẫu `M01`–`M10` đúng 4 key `id`, `scenario`, `task_type`, `raw_input`.
- [ ] Có script/lệnh test chạy qua 10 mẫu `samples/s4_samples.json` và tự động xuất `reports/redaction_log.json`.
- [ ] Mẫu `BLOCKED` trả đúng `guard_status == "BLOCKED"` để `main.py` dừng trước bước LLM.
- [ ] `log_audit()` ghi nối được nhiều dòng JSON hợp lệ vào `reports/audit_log.jsonl`.