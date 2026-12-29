"""Kiểm tra logic thực tế của code do AI sinh ra trước khi gọi evaluate_qa().

Thiết kế an toàn:
- KHÔNG exec/eval trực tiếp code không tin cậy trong tiến trình chính.
- Với bài toán Discount: kiểm tra AST (allowlist import, chặn builtin/dunder nguy hiểm)
  rồi chạy trong subprocess cô lập (`python -I`, restricted builtins, timeout 3s).
- Với code Python khác: kiểm tra cú pháp bằng `ast.parse`.
- Với SQL / `.env` / cấu hình không phải Python: bỏ qua AST Python (`non_python_skipped`).
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from typing import Any

from src.qa.qa_gate import DISCOUNT_CASES

ALLOWED_IMPORTS = frozenset({"datetime", "calendar", "math", "decimal"})
BLOCKED_CALL_NAMES = frozenset({
    "open",
    "exec",
    "eval",
    "compile",
    "__import__",
    "input",
    "breakpoint",
    "globals",
    "locals",
    "vars",
    "getattr",
    "setattr",
    "delattr",
})
SANDBOX_TIMEOUT_SEC = 3

_NON_PYTHON_SQL_RE = re.compile(r"^\s*(SELECT|INSERT|UPDATE|DELETE|WITH|CREATE|ALTER)\b", re.IGNORECASE)
_ENV_LINE_RE = re.compile(r"^\s*[A-Z][A-Z0-9_]*\s*=\s*\S+", re.MULTILINE)
_PYTHON_DEF_RE = re.compile(r"^\s*(?:def|class|import|from)\s+\w+", re.MULTILINE)
_PYTEST_CODE_RE = re.compile(r"(?m)^\s*(?:import\s+pytest|from\s+pytest\b|def\s+test_)")

_SANDBOX_RUNNER = r"""
import json
import sys

ALLOWED_IMPORTS = {"datetime", "calendar", "math", "decimal"}
_real_import = __import__

def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = name.split(".", 1)[0]
    if root not in ALLOWED_IMPORTS:
        raise ImportError(f"blocked import: {name}")
    return _real_import(name, globals, locals, fromlist, level)

SAFE_BUILTINS = {
    "__import__": _safe_import,
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "dict": dict,
    "float": float,
    "int": int,
    "isinstance": isinstance,
    "len": len,
    "list": list,
    "max": max,
    "min": min,
    "range": range,
    "round": round,
    "set": set,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "type": type,
    "Exception": Exception,
    "ValueError": ValueError,
    "TypeError": TypeError,
    "ZeroDivisionError": ZeroDivisionError,
}

def main():
    payload = json.loads(sys.stdin.read())
    code = payload["code"]
    cases = payload["cases"]
    ns = {"__builtins__": SAFE_BUILTINS}
    try:
        exec(compile(code, "<candidate>", "exec"), ns)
    except Exception as exc:
        print(json.dumps({"passed": False, "detail": f"runtime error on load: {type(exc).__name__}: {exc}"}))
        return

    fn = ns.get("calculate_discount")
    if not callable(fn):
        print(json.dumps({"passed": False, "detail": "missing callable calculate_discount"}))
        return

    for amount, date_str, expected in cases:
        try:
            actual = fn(amount, date_str)
        except Exception as exc:
            print(json.dumps({
                "passed": False,
                "detail": f"case ({amount}, {date_str!r}) raised {type(exc).__name__}: {exc}",
            }))
            return
        if type(actual) is not int or actual != expected:
            print(json.dumps({
                "passed": False,
                "detail": f"case ({amount}, {date_str!r}) expected {expected} (int), got {actual!r} ({type(actual).__name__})",
            }))
            return

    for date_str in ("15/06", "01/01"):
        try:
            fn(-1, date_str)
        except ValueError:
            continue
        except Exception as exc:
            print(json.dumps({
                "passed": False,
                "detail": f"negative amount (-1, {date_str!r}) raised {type(exc).__name__} instead of ValueError",
            }))
            return
        print(json.dumps({
            "passed": False,
            "detail": f"negative amount (-1, {date_str!r}) did not raise ValueError",
        }))
        return

    print(json.dumps({"passed": True, "detail": f"all {len(cases)} discount cases + negative checks passed"}))

main()
"""


def _check_ast_safety(code: str) -> tuple[bool, str]:
    """Kiểm tra cú pháp Python và chặn import / builtin / dunder nguy hiểm."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, f"syntax error: {exc.msg} (line {exc.lineno})"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root not in ALLOWED_IMPORTS:
                    return False, f"blocked import: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root = mod.split(".", 1)[0]
            if node.level or root not in ALLOWED_IMPORTS:
                return False, f"blocked import: from {mod}"
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in BLOCKED_CALL_NAMES:
                return False, f"blocked call: {node.func.id}"
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr.endswith("__"):
            return False, f"blocked dunder attribute: {node.attr}"

    return True, "ast_safe"


def _run_discount_sandbox(code: str) -> tuple[bool, str]:
    """Chạy kiểm thử bài toán Discount trong subprocess cô lập có timeout."""
    safe, reason = _check_ast_safety(code)
    if not safe:
        return False, reason

    payload = json.dumps({"code": code, "cases": DISCOUNT_CASES})
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _SANDBOX_RUNNER],
            input=payload,
            capture_output=True,
            text=True,
            timeout=SANDBOX_TIMEOUT_SEC,
            encoding="utf-8",
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"sandbox timeout after {SANDBOX_TIMEOUT_SEC}s"
    except OSError as exc:
        return False, f"sandbox failed to start: {exc}"

    out = proc.stdout.strip().splitlines()
    if proc.returncode != 0 or not out:
        err = (proc.stderr or "").strip().splitlines()
        return False, f"sandbox exited {proc.returncode}: {err[-1] if err else 'no output'}"

    try:
        result = json.loads(out[-1])
    except json.JSONDecodeError:
        return False, "sandbox returned invalid JSON"

    return bool(result.get("passed")), str(result.get("detail", ""))


def _is_discount_task(raw_input: str, code: str) -> bool:
    # Nếu code có định nghĩa hàm calculate_discount -> LUÔN chấm thật trong discount_sandbox.
    if "def calculate_discount" in code:
        return True
    # Nếu chỉ là file test pytest (vd: M10, không định nghĩa calculate_discount) -> check cú pháp Python.
    if _PYTEST_CODE_RE.search(code):
        return False
    return "calculate_discount" in raw_input.lower() and bool(_PYTHON_DEF_RE.search(code))


def _is_likely_non_python(code: str) -> bool:
    stripped = code.strip()
    if not stripped:
        return True
    if _PYTHON_DEF_RE.search(stripped):
        return False
    if _NON_PYTHON_SQL_RE.match(stripped):
        return True
    if _ENV_LINE_RE.search(stripped):
        return True
    return False


def evaluate_code_logic(raw_input: str, parsed: dict[str, Any] | None) -> tuple[bool, str, str]:
    """Kiểm tra logic của output đã qua JSON validation.

    Returns:
        (logic_passed, logic_check_mode, logic_detail)
    """
    if not isinstance(parsed, dict):
        return False, "skipped_invalid_json", "JSON validation failed"

    code = str(parsed.get("code", ""))
    if not code.strip():
        return False, "empty_code", "code field is empty"

    if _is_discount_task(raw_input, code):
        passed, detail = _run_discount_sandbox(code)
        return passed, "discount_sandbox", detail

    if _is_likely_non_python(code):
        return True, "non_python_skipped", "not python code"

    try:
        ast.parse(code)
    except SyntaxError as exc:
        return False, "python_syntax", f"syntax error: {exc.msg} (line {exc.lineno})"

    return True, "python_syntax", "valid python syntax"
