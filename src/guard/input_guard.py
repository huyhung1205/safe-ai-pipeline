"""Step 1 - Input Guard (Session 1).

Chặn input không hợp lệ trước khi vào bước Redact / LLM.

AI Attribution
- Công cụ: Claude Code (Claude Opus 5.5) viết code theo docs/TASK_A_SECURITY.md.
- Mục đích: kiểm tra input rỗng / quá dài / sai kiểu.
- Phần do người làm: chọn yêu cầu theo docs của repo, duyệt plan, kiểm tra kết quả test.
- Kiểm tra: tests/test_guard.py.
"""

MAX_INPUT_CHARS = 4000

# Session 1: câu tiếng Việt 53 ký tự = 16 token (~3.3 ký tự/token),
# nên ước lượng theo len/3 để không đánh giá thấp số token của tiếng Việt.
CHARS_PER_TOKEN = 3


def estimate_tokens(text: str) -> int:
    """Ước lượng thô số token (thiên về an toàn cho tiếng Việt)."""
    return -(-len(text) // CHARS_PER_TOKEN)  # làm tròn lên


def check_input(raw_input: str) -> tuple[bool, str]:
    """Trả (True, "OK") nếu input hợp lệ, ngược lại (False, "<lý do>")."""
    if not isinstance(raw_input, str):
        return False, f"Input must be a string, got {type(raw_input).__name__}"
    if not raw_input.strip():
        return False, "Empty input"
    if len(raw_input) > MAX_INPUT_CHARS:
        return False, f"Input too long: {len(raw_input)} > {MAX_INPUT_CHARS} chars"
    return True, "OK"
