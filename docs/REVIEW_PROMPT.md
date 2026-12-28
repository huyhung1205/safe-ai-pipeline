Bạn là Senior QA & Tech Lead. Hãy kiểm tra code trong repo vừa merge so với yêu cầu task đính kèm (`docs/TASK_A_SECURITY.md` hoặc `docs/TASK_C_VALIDATOR_QA.md`).

Hãy chấm theo đúng 4 mục:
1. **Checklist file & chữ ký hàm:** Liệt kê từng file và hàm bắt buộc — Đạt / Thiếu / Sai tên tham số hoặc kiểu trả về.
2. **Kiểm tra Data Contract:** Output của module có khớp `docs/00_OVERVIEW.md` để ghép thẳng vào `main.py` không?
3. **Edge cases & Bảo mật:** Có xử lý đúng trường hợp biên (như `BLOCKED` dừng pipeline, 4 lỗi JSON, biên Discount `999_999`, ngày lễ, cap `18%`, số âm) và có lộ dữ liệu mật/key không?
4. **Kết luận:** `PASS` (merge/tích hợp được ngay) hoặc `FIX NEEDED` (kèm danh sách lỗi cụ thể cần sửa theo file và dòng code).