"""Prompt Library loader & renderer for Safe AI Pipeline (Task B)."""

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
PLACEHOLDER = "{{code_snippet}}"

TEMPLATE_ALIASES: dict[str, str] = {
    "debug": "debug_v1",
    "review": "review_v1",
    "generate": "generate_v1",
}


def _normalize_template_name(template_name: str) -> str:
    """Chuẩn hóa tên template ngắn (debug/review/generate) sang bản có version."""
    cleaned = template_name.strip()
    if cleaned.endswith(".md"):
        cleaned = cleaned[:-3]
    return TEMPLATE_ALIASES.get(cleaned, cleaned)


def build_prompt(template_name: str, sanitized_input: str) -> dict:
    """Load prompt template, thay thế {{code_snippet}} và trả về before/after."""
    normalized = _normalize_template_name(template_name)
    template_path = PROMPTS_DIR / f"{normalized}.md"

    if not template_path.is_file():
        raise FileNotFoundError(
            f"Không tìm thấy prompt template '{normalized}' tại: {template_path}"
        )

    template_content = template_path.read_text(encoding="utf-8")
    rendered = template_content.replace(PLACEHOLDER, sanitized_input)

    return {
        "prompt_template": normalized,
        "before": sanitized_input,
        "prompt_rendered": rendered,
    }


if __name__ == "__main__":
    sample_inputs = {
        "debug": "def add(a, b):\n    return a - b",
        "review": "def calculate_discount(amount, is_holiday):\n    return amount * 0.1",
        "generate": "Viết hàm greet(name: str) -> str trả về lời chào.",
    }

    for short_name, snippet in sample_inputs.items():
        for variant in (short_name, f"{short_name}_v1"):
            res = build_prompt(variant, snippet)
            assert res["prompt_template"] == f"{short_name}_v1"
            assert res["before"] == snippet
            assert PLACEHOLDER not in res["prompt_rendered"]
            assert snippet in res["prompt_rendered"]
            print(
                f"[OK] {variant} -> {res['prompt_template']} "
                f"(len={len(res['prompt_rendered'])})"
            )

    try:
        build_prompt("non_existent_v1", "test")
    except FileNotFoundError as exc:
        print(f"[OK] FileNotFoundError raised as expected: {exc}")
