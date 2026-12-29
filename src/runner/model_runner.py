import json
import time
import urllib.error
import urllib.request
from typing import Any

LM_STUDIO_URL = "http://localhost:1234/api/v1/chat"
MODELS = {
    "gemma-4": "google/gemma-4-e4b",
    "qwen-3.5": "qwen/qwen3.5-9b",
}


def _extract_text(data: dict[str, Any]) -> str:
    """Lấy text phản hồi từ JSON trả về của LM Studio /api/v1/chat."""
    # Trường hợp native response dạng {"output": [{"type": "message", "content": "..."}]}
    if isinstance(data.get("output"), list):
        # Ưu tiên chỉ lấy phần trả lời chính (type="message"), bỏ qua block nháp "reasoning".
        message_parts = [
            str(item["content"])
            for item in data["output"]
            if isinstance(item, dict) and item.get("type") == "message" and "content" in item
        ]
        if message_parts:
            return "\n".join(message_parts).strip()

        parts = []
        for item in data["output"]:
            if isinstance(item, dict) and "content" in item:
                parts.append(str(item["content"]))
        if parts:
            return "\n".join(parts).strip()

    # Trường hợp trả trực tiếp ở trường text / response / content
    for key in ("content", "response", "text", "message"):
        val = data.get(key)
        if isinstance(val, str):
            return val.strip()
        if isinstance(val, dict) and isinstance(val.get("content"), str):
            return val["content"].strip()

    # Trường hợp OpenAI-compatible fallback
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        msg = choices[0].get("message", {})
        if isinstance(msg, dict) and isinstance(msg.get("content"), str):
            return msg["content"].strip()

    return json.dumps(data, ensure_ascii=False)


def call_model(
    model_id: str,
    prompt: str,
    system_prompt: str = "You are a concise coding assistant. Return ONLY valid JSON.",
    timeout: int = 180,
) -> dict[str, Any]:
    payload = {
        "model": model_id,
        "system_prompt": system_prompt,
        "input": prompt,
        "temperature": 0.1,         # Ổn định JSON hơn -> giảm retry 1/1
    }
    req = urllib.request.Request(
        LM_STUDIO_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            latency_ms = int((time.perf_counter() - start) * 1000)
            data = json.loads(body)
            return {
                "model_id": model_id,
                "raw": _extract_text(data),
                "latency_ms": latency_ms,
                "error": None,
            }
    except urllib.error.HTTPError as e:
        latency_ms = int((time.perf_counter() - start) * 1000)
        detail = e.read().decode("utf-8", errors="ignore")
        return {
            "model_id": model_id,
            "raw": "",
            "latency_ms": latency_ms,
            "error": f"HTTP {e.code}: {detail}",
        }
    except Exception as e:
        latency_ms = int((time.perf_counter() - start) * 1000)
        return {
            "model_id": model_id,
            "raw": "",
            "latency_ms": latency_ms,
            "error": str(e),
        }


def run_models(
    prompt: str,
    system_prompt: str = "You are a concise coding assistant. Return ONLY valid JSON.",
) -> dict[str, dict[str, Any]]:
    """Chạy lần lượt cả 2 model local theo đúng Data Contract của dự án."""
    results: dict[str, dict[str, Any]] = {}
    for short_name, model_id in MODELS.items():
        results[short_name] = call_model(
            model_id=model_id,
            prompt=prompt,
            system_prompt=system_prompt,
        )
    return results


if __name__ == "__main__":
    test_prompt = "What is your favorite color?"
    test_system = "You answer only in rhymes."
    output = run_models(test_prompt, system_prompt=test_system)
    print(json.dumps(output, ensure_ascii=False, indent=2))