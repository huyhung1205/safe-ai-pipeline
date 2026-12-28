"""Step 2 - Classify & Redact (Session 3, Session 4).

Phân loại input thành SAFE / REDACTED / BLOCKED và che dữ liệu nhạy cảm
bằng nhãn [REDACTED_*] trước khi gửi cho LLM.

AI Attribution
- Công cụ: Claude Code (Claude Opus 5.5) viết code theo docs/TASK_A_SECURITY.md.
- Nguồn kế thừa: regex JWT, API key `sk-`, email, SĐT lấy từ bài Session 3
  (mask-sensitive.js) và Session 4 (redact.js), chuyển sang Python.
- Phần do Claude Code thêm: mẫu password / chuỗi kết nối có mật khẩu,
  `api_key=`, `Bearer <token>`, luật BLOCKED theo từ khóa Confidential / Proprietary IP.
- Phần do người làm: chọn yêu cầu theo docs của repo, duyệt plan, kiểm tra kết quả test.
- Kiểm tra: tests/test_redactor.py và `python -m src.redact`.
"""

import re
import unicodedata

SAFE = "SAFE"
REDACTED = "REDACTED"
BLOCKED = "BLOCKED"

# Dữ liệu Confidential / Proprietary IP -> chặn hẳn, không che rồi gửi.
BLOCK_PATTERNS = [
    re.compile(r"\bconfidential\b", re.IGNORECASE),
    re.compile(r"\bproprietary\b", re.IGNORECASE),
    re.compile(r"\binternal[\s_-]+only\b", re.IGNORECASE),
    re.compile(r"\btrade[\s_-]+secrets?\b", re.IGNORECASE),
    re.compile(r"độc quyền", re.IGNORECASE),
    re.compile(r"tài liệu nội bộ", re.IGNORECASE),
    re.compile(r"không chia sẻ", re.IGNORECASE),
    re.compile(r"bí mật", re.IGNORECASE),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]

# Giá trị đã che rồi thì không che lại.
_NOT_REDACTED = r"(?!\[REDACTED_)"

# (action, nhãn, regex). Thứ tự quan trọng: mẫu cụ thể chạy trước
# để mẫu SĐT không "ăn" chữ số nằm trong key / token.
REDACT_RULES = [
    ("masked_token", "[REDACTED_TOKEN]",
     re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+")),                       # JWT (Session 4)
    ("masked_token", "[REDACTED_TOKEN]",
     re.compile(r"(?<=Bearer )" + _NOT_REDACTED + r"[A-Za-z0-9._~+/=-]{8,}")),
    ("masked_token", "[REDACTED_TOKEN]",
     re.compile(r"(?i)\b(\w*token\s*[=:]\s*)" + _NOT_REDACTED + r"(?:\"[^\"]*\"|'[^']*'|[^\s\"',]+)")),
    ("masked_api_key", "[REDACTED_API_KEY]",
     re.compile(r"\bsk-[A-Za-z0-9_-]{10,}")),                            # Session 3/4
    ("masked_api_key", "[REDACTED_API_KEY]",
     re.compile(r"(?i)\b(api[_-]?key\s*[=:]\s*)" + _NOT_REDACTED + r"(?:\"[^\"]*\"|'[^']*'|[^\s\"',]+)")),
    ("masked_password", "[REDACTED_PASSWORD]",
     # scheme://user:password@host  (mật khẩu có thể chứa @ nên lấy tới @ cuối cùng)
     re.compile(r"(://[^:/\s@]+:)" + _NOT_REDACTED + r"\S+(?=@[^@\s/]+)")),
    ("masked_password", "[REDACTED_PASSWORD]",
     re.compile(r"(?i)\b((?:password|passwd|pwd|mật khẩu)\s*[=:]\s*)" + _NOT_REDACTED
                + r"(?:\"[^\"]*\"|'[^']*'|\S+)")),
    ("masked_email", "[REDACTED_EMAIL]",
     re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),  # Session 3/4
    ("masked_phone", "[REDACTED_PHONE]",
     re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.-]?\d){9}(?!\d)")),          # Session 3/4
]

# Thứ tự cố định của redaction_actions trong output.
ACTION_ORDER = ["masked_token", "masked_api_key", "masked_password", "masked_email", "masked_phone"]


def _replacement(label: str):
    """Giữ lại tiền tố trong nhóm 1 (tên khóa, dấu '=') nếu có, chỉ che phần giá trị."""

    def repl(m: re.Match) -> str:
        return (m.group(1) if m.re.groups else "") + label

    return repl


def is_blocked(text: str) -> bool:
    return any(p.search(text) for p in BLOCK_PATTERNS)


def classify_and_redact(raw_input: str) -> dict:
    """Trả {"guard_status", "sanitized_input", "redaction_actions"}.

    - BLOCKED: dữ liệu Confidential / Proprietary IP. sanitized_input = "" để
      nội dung không đi tiếp tới LLM và không bị ghi vào log.
    - REDACTED: có ít nhất một giá trị bị che bằng [REDACTED_*].
    - SAFE: không có gì cần che.
    """
    text = unicodedata.normalize("NFC", raw_input)

    if is_blocked(text):
        return {"guard_status": BLOCKED, "sanitized_input": "", "redaction_actions": ["blocked_confidential"]}

    fired = set()
    for action, label, pattern in REDACT_RULES:
        text, n = pattern.subn(_replacement(label), text)
        if n:
            fired.add(action)

    actions = [a for a in ACTION_ORDER if a in fired]
    return {
        "guard_status": REDACTED if actions else SAFE,
        "sanitized_input": text,
        "redaction_actions": actions,
    }
