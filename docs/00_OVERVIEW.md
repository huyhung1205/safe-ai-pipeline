# Safe AI Coding Assistant Pipeline — Tổng quan dự án

## 1. Mục tiêu
Xây dựng chương trình **Python CLI** chạy **1 lệnh duy nhất** nhận yêu cầu coding (`debug`, `review`, `generate`), xử lý an toàn qua pipeline 8 bước, so sánh **2 model local** (`google/gemma-4-e4b` và `qwen/qwen3.5-9b` trên LM Studio tại máy B), kiểm định JSON Schema, chạy test logic bài toán **Discount**, và ghi audit log truy vết với quyết định `Accept / Fix / Reject`.

Toàn bộ bằng chứng trong `reports/` phải do pipeline tự động sinh ra (không viết tay).

## 2. Luồng 8 bước & Phân vai

```text
[Input người dùng]
   │
   ├─► (1) Guard: chặn rỗng / quá dài            ──┐
   ├─► (2) Redact: che dữ liệu mật; BLOCKED        ├──► A (feat/security-audit)
   │       -> DỪNG PIPELINE NGAY                   │
   │                                               │
   ├─► (3) Prompt Builder (Role/Context/Task)     ──┐
   ├─► (4) Prompt Library (3 templates v1)         ├──► B (main - tích hợp)
   ├─► (5) Model Runner (Gemma 4 + Qwen 3.5)      ──┘
   │                                               │
   ├─► (6) JSON Validator (bắt 4 lỗi + retry)     ──┐
   ├─► (7) QA Gate & Discount Tests (oracle)       ├──► C (feat/validator-qa)
   │                                               │
   └─► (8) Audit Log (ghi nối JSONL)             ◄──── A (chạy cuối luồng)
```

## 3. Data Contract chung

```json
{
  "request_id": "REQ-001",
  "scenario": "safe | redacted | blocked",
  "raw_input": "...",
  "guard_status": "SAFE | REDACTED | BLOCKED",
  "redaction_actions": [],
  "sanitized_input": "...",
  "prompt_template": "review_v1",
  "prompt_rendered": "...",
  "model_outputs": {
    "gemma-4": { "raw": "...", "latency_ms": 0 },
    "qwen-3.5": { "raw": "...", "latency_ms": 0 }
  },
  "validation_result": { "valid": true, "errors": [], "retries": 0, "parsed": {} },
  "qa_result": { "syntax": "PASS", "logic": "PASS" },
  "decision": "Accept | Fix | Reject"
}
```

## 4. Quy tắc Git & Mốc thời gian
- **A** code trên branch `feat/security-audit`
- **C** code trên branch `feat/validator-qa`
- **B** code trên `main` và ghép nối `A -> B -> C -> A` trong `main.py`
- Chỉ dùng **mock data**, tuyệt đối không commit `.env`, API key hoặc dữ liệu confidential.