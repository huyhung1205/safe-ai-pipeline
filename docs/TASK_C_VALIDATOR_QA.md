# TASK C — JSON Schema Validator, Discount Oracle & QA Gate

- **Người phụ trách:** Trương Gia Khang
- **Branch Git:** `feat/validator-qa`
- **Không cần cài model local.** Làm thuần Python + `jsonschema` + `pytest`.
- **Tái sử dụng:** Session 5–6 (Discount tests & QA log), Session 9 (JSON schema & parse an toàn).

## Vị trí trong pipeline
Bạn giữ **cổng kiểm định chất lượng** (Steps 6–7): đảm bảo output từ AI đúng định dạng JSON, đúng logic nghiệp vụ Discount và gán nhãn `Accept / Fix / Reject`.

## Files cần tạo / sửa

### 1. `schemas/output_schema.json`
- Quy định cứng các trường bắt buộc (ví dụ: `task_type` là enum `["debug", "review", "generate"]`, `summary`, `code`, `reason` có giới hạn độ dài).

### 2. `src/validator/json_validator.py`
- Hàm bắt buộc: `validate_output(raw_text: str) -> dict`
- Bắt đủ **4 lỗi bắt buộc**: `syntax`, `missing field`, `enum`, `length`.
- Trả về: `{"valid": bool, "errors": list[str], "parsed": dict | None}`.

### 3. `src/qa/qa_gate.py`
- Hàm bắt buộc: `evaluate_qa(validation_result: dict, logic_passed: bool) -> dict`
- Trả về: `{"syntax": "PASS" | "FAIL", "logic": "PASS" | "FAIL", "decision": "Accept" | "Fix" | "Reject"}`.

### 4. `tests/test_discount.py` & `tests/test_validator.py`
- Test oracle bài toán **Discount** phủ đủ các biên:
  - `999_999` -> `0%`
  - `1_000_000` -> `5%`
  - `5_000_000` -> `10%`
  - `10_000_000` -> `15%`
  - Ngày lễ (`01/01`, `30/04`, `01/05`, `02/09`): `+5%` nếu đơn `>= 1_000_000`
  - **Cap tối đa 18%**, **làm tròn xuống đến đồng**, **giá trị âm** -> raise `ValueError`.
- Test bắt đủ 4 mẫu JSON lỗi giả lập (`syntax`, `missing field`, `enum`, `length`).

## Tiêu chí nghiệm thu (Definition of Done)
- [ ] Có đủ 5 file đúng đường dẫn và đúng chữ ký hàm.
- [ ] `pytest` pass 100% các case Discount và 4 case JSON lỗi.
- [ ] Không sửa code của A hay B.