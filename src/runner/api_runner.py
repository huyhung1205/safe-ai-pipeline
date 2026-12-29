"""Cloud LLM API Runner (OpenAI-compatible, hỗ trợ 2 model) cho nhánh feat/api-provider.

Dùng thuần thư viện chuẩn Python (`urllib.request`, `json`, `time`, `os`, `pathlib`).
Đọc cấu hình từ biến môi trường hoặc file `.env` ở thư mục gốc:
  - LLM_API_BASE  (vd: https://api.openai.com/v1)
  - LLM_API_KEY   (API key bí mật — tuyệt đối không commit hoặc ghi vào log)
  - LLM_MODEL_1   (model 1, vd: gpt-4o-mini; fallback về LLM_MODEL_NAME)
  - LLM_MODEL_2   (model 2, vd: gpt-4.1-mini)
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_API_BASE = "https://api.openai.com/v1"
DEFAULT_MODEL_1 = "gpt-4o-mini"
DEFAULT_MODEL_2 = "gpt-4.1-mini"
DEFAULT_SYSTEM_PROMPT = "You are a concise coding assistant. Return ONLY valid JSON."
ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
MAX_RATE_LIMIT_RETRIES = 5
DEFAULT_MAX_TOKENS = 1500
_RETRY_AFTER_RE = re.compile(r"try again in\s+([\d.]+)\s*s", re.IGNORECASE)

_PLACEHOLDER_KEYS = {"", "your_api_key_here", "YOUR_API_KEY_HERE", "REPLACE_ME"}


def load_dotenv(path: Path = ENV_PATH) -> None:
    """Đọc file .env bằng thư viện chuẩn Python (không ghi đè biến đã có sẵn)."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def _scrub_secret(text: str, api_key: str) -> str:
    """Đảm bảo API key không bao giờ bị lộ trong thông báo lỗi."""
    if api_key and api_key in text:
        return text.replace(api_key, "[REDACTED_API_KEY]")
    return text


def _short_model_name(model_id: str) -> str:
    """Lấy tên ngắn gọn của model (phần sau dấu '/'), vd: openai/gpt-oss-20b -> gpt-oss-20b."""
    return model_id.rsplit("/", 1)[-1].strip() or model_id


def get_api_config() -> tuple[str, str, dict[str, str]]:
    """Lấy (api_base, api_key, models) sau khi nạp .env."""
    load_dotenv()
    api_base = os.environ.get("LLM_API_BASE", DEFAULT_API_BASE).strip().rstrip("/")
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    model_1 = (
        os.environ.get("LLM_MODEL_1")
        or os.environ.get("LLM_MODEL_NAME")
        or DEFAULT_MODEL_1
    ).strip() or DEFAULT_MODEL_1
    model_2 = os.environ.get("LLM_MODEL_2", DEFAULT_MODEL_2).strip() or DEFAULT_MODEL_2

    name_1 = _short_model_name(model_1)
    name_2 = _short_model_name(model_2)
    if name_1 == name_2:
        name_1, name_2 = f"{name_1}-1", f"{name_2}-2"
    return api_base, api_key, {name_1: model_1, name_2: model_2}


def call_api_model(
    model_id: str,
    prompt: str,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    temperature: float = 0.1,
    max_tokens: int | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    """Gọi 1 model OpenAI-compatible tại `{LLM_API_BASE}/chat/completions`."""
    api_base, api_key, _ = get_api_config()

    if max_tokens is None:
        raw_max = os.environ.get("LLM_MAX_TOKENS", str(DEFAULT_MAX_TOKENS)).strip()
        try:
            max_tokens = int(raw_max)
        except ValueError:
            max_tokens = DEFAULT_MAX_TOKENS

    if api_key in _PLACEHOLDER_KEYS:
        return {
            "model_id": model_id,
            "raw": "",
            "latency_ms": 0,
            "error": "Missing or placeholder LLM_API_KEY. Please set a valid key in .env.",
        }

    url = f"{api_base}/chat/completions"
    payload: dict[str, Any] = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "safe-ai-pipeline/1.0",
    }

    start = time.perf_counter()
    body = ""
    latency_ms = 0
    dropped_json_mode = False
    rate_limit_attempts = 0
    while True:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8")
                latency_ms = int((time.perf_counter() - start) * 1000)
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="ignore")
            # Nếu provider báo json_validate_failed (hay gặp ở reasoning model / output dài),
            # tự động bỏ response_format và gọi lại 1 lần để Validator của pipeline tự chấm.
            if (
                e.code == 400
                and "json_validate_failed" in detail
                and not dropped_json_mode
                and "response_format" in payload
            ):
                dropped_json_mode = True
                payload.pop("response_format", None)
                if "max completion tokens reached" in detail:
                    payload["max_tokens"] = min(max_tokens * 2, 2500)
                print(
                    f"    -> [{model_id}] json_validate_failed (400), retrying without response_format...",
                    flush=True,
                )
                continue
            is_rate_limit = e.code == 429 and "rate_limit_exceeded" in detail
            if is_rate_limit and rate_limit_attempts < MAX_RATE_LIMIT_RETRIES:
                rate_limit_attempts += 1
                match = _RETRY_AFTER_RE.search(detail)
                wait_sec = min(float(match.group(1)) + 2.0, 65.0) if match else 10.0
                print(
                    f"    -> [{model_id}] rate limit (429), waiting {wait_sec:.1f}s "
                    f"(attempt {rate_limit_attempts}/{MAX_RATE_LIMIT_RETRIES})...",
                    flush=True,
                )
                time.sleep(wait_sec)
                continue
            latency_ms = int((time.perf_counter() - start) * 1000)
            return {
                "model_id": model_id,
                "raw": "",
                "latency_ms": latency_ms,
                "error": f"HTTP {e.code}: {_scrub_secret(detail, api_key)}",
            }
        except Exception as e:
            latency_ms = int((time.perf_counter() - start) * 1000)
            return {
                "model_id": model_id,
                "raw": "",
                "latency_ms": latency_ms,
                "error": _scrub_secret(str(e), api_key),
            }

    try:
        data = json.loads(body)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            return {
                "model_id": model_id,
                "raw": "",
                "latency_ms": latency_ms,
                "error": "JSON parse error: missing choices in API response",
            }
        message = choices[0].get("message", {})
        content = message.get("content", "")
        if not isinstance(content, str):
            content = str(content)
        return {
            "model_id": model_id,
            "raw": content.strip(),
            "latency_ms": latency_ms,
            "error": None,
        }
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as e:
        return {
            "model_id": model_id,
            "raw": "",
            "latency_ms": latency_ms,
            "error": f"JSON parse error: {_scrub_secret(str(e), api_key)}",
        }


def run_api_model(
    prompt: str,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    temperature: float = 0.1,
    max_tokens: int | None = None,
    timeout: int = 60,
) -> dict[str, dict[str, Any]]:
    """Chạy tuần tự cả 2 model API theo đúng Data Contract của dự án."""
    _, _, models = get_api_config()
    return {
        short_name: call_api_model(
            model_id=model_id,
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )
        for short_name, model_id in models.items()
    }


if __name__ == "__main__":
    output = run_api_model("Return JSON: {\"ok\": true}")
    print(json.dumps(output, ensure_ascii=False, indent=2))
