from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import httpx
from langsmith import traceable

from offerpilot.config import get_settings

logger = logging.getLogger("offerpilot.llm")


class LLMError(RuntimeError):
    pass


def llm_ready() -> bool:
    return get_settings().llm_enabled


def _endpoint() -> str:
    settings = get_settings()
    base = (settings.openai_base_url or "https://api.deepseek.com").rstrip("/")
    if base.endswith("/v1"):
        return f"{base}/chat/completions"
    return f"{base}/v1/chat/completions"


def _log_deepseek_sample(
    *,
    model: str,
    ok: bool,
    latency_ms: float,
    user_preview: str,
    content_preview: str,
    usage: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    """Debug-only DeepSeek trace (set OFFERPILOT_LLM_DEBUG=1 to print)."""
    usage = usage or {}
    line = (
        f"[DeepSeek] ok={ok} model={model} latency_ms={latency_ms:.0f} "
        f"in={usage.get('prompt_tokens', '-')} out={usage.get('completion_tokens', '-')} "
        f"user={user_preview!r} content={content_preview!r}"
    )
    if error:
        line += f" error={error!r}"
    logger.debug(line)
    import os

    if os.getenv("OFFERPILOT_LLM_DEBUG", "").strip() in {"1", "true", "TRUE", "yes"}:
        print(line, flush=True)


def _attach_usage_to_run(usage: dict[str, Any] | None, model: str) -> None:
    """Best-effort token metadata on current LangSmith run."""
    if not usage:
        return
    try:
        from langsmith.run_helpers import get_current_run_tree

        rt = get_current_run_tree()
        if rt is None:
            return
        prompt = usage.get("prompt_tokens")
        completion = usage.get("completion_tokens")
        total = usage.get("total_tokens")
        meta = {
            "ls_provider": "deepseek",
            "ls_model_name": model,
        }
        if prompt is not None:
            meta["prompt_tokens"] = prompt
        if completion is not None:
            meta["completion_tokens"] = completion
        if total is not None:
            meta["total_tokens"] = total
        # usage_metadata is picked up by LangSmith LLM run UI when present
        rt.extra = {**(getattr(rt, "extra", None) or {}), **meta}
        if hasattr(rt, "set"):
            try:
                rt.set(
                    usage_metadata={
                        "input_tokens": prompt,
                        "output_tokens": completion,
                        "total_tokens": total,
                    }
                )
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        pass


@traceable(name="chat_completions", run_type="llm")
def chat(
    *,
    system: str,
    user: str,
    temperature: float = 0.2,
    max_tokens: int = 2048,
    timeout: float = 60.0,
) -> str:
    """Call DeepSeek (OpenAI-compatible) chat completions. Raises LLMError on failure."""
    settings = get_settings()
    if not settings.llm_api_key:
        raise LLMError("LLM API key not configured")

    model = settings.llm_model
    payload = {
        "model": model,
        # Flash/Pro 默认 thinking 时 content 常为空；工具/JSON 路径关闭思考
        "thinking": {"type": "disabled"},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }
    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(_endpoint(), headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPError as exc:
        _log_deepseek_sample(
            model=model,
            ok=False,
            latency_ms=(time.perf_counter() - t0) * 1000,
            user_preview=(user or "")[:80],
            content_preview="",
            error=str(exc)[:160],
        )
        raise LLMError(f"DeepSeek request failed: {exc}") from exc

    latency_ms = (time.perf_counter() - t0) * 1000
    usage = data.get("usage") if isinstance(data, dict) else None
    usage_dict = usage if isinstance(usage, dict) else None
    try:
        msg = data["choices"][0]["message"]
        content = (msg.get("content") or "").strip()
        if not content:
            # 兼容偶发仍走 thinking 的响应
            content = (msg.get("reasoning_content") or "").strip()
        if not content:
            _log_deepseek_sample(
                model=model,
                ok=False,
                latency_ms=latency_ms,
                user_preview=(user or "")[:80],
                content_preview="",
                usage=usage_dict,
                error="empty_content",
            )
            raise LLMError(f"Empty DeepSeek content: {data!r}")
        _attach_usage_to_run(usage_dict, str(data.get("model") or model))
        _log_deepseek_sample(
            model=str(data.get("model") or model),
            ok=True,
            latency_ms=latency_ms,
            user_preview=(user or "")[:80],
            content_preview=content[:120],
            usage=usage_dict,
        )
        return content
    except (KeyError, IndexError, TypeError) as exc:
        _log_deepseek_sample(
            model=model,
            ok=False,
            latency_ms=latency_ms,
            user_preview=(user or "")[:80],
            content_preview="",
            usage=usage_dict,
            error=f"bad_shape:{exc}",
        )
        raise LLMError(f"Unexpected DeepSeek response: {data!r}") from exc


def chat_json(
    *,
    system: str,
    user: str,
    temperature: float = 0.1,
    max_tokens: int = 2048,
    timeout: float = 60.0,
) -> dict[str, Any] | list[Any]:
    """Ask model for JSON only; parse and return."""
    text = chat(
        system=system + "\n只输出合法 JSON，不要 Markdown 代码块。",
        user=user,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout,
    )
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        m = re.search(r"(\{.*\}|\[.*\])", cleaned, re.S)
        if not m:
            raise LLMError(f"JSON parse failed: {cleaned[:200]}")
        return json.loads(m.group(1))


def safe_chat(**kwargs: Any) -> str | None:
    if not llm_ready():
        logger.debug("[DeepSeek] skipped: llm_ready=False (no API key)")
        return None
    try:
        return chat(**kwargs)
    except LLMError as exc:
        logger.warning("DeepSeek safe_chat failed: %s", exc)
        return None


def safe_chat_json(**kwargs: Any) -> dict[str, Any] | list[Any] | None:
    if not llm_ready():
        logger.debug("[DeepSeek] skipped json: llm_ready=False (no API key)")
        return None
    try:
        return chat_json(**kwargs)
    except (LLMError, json.JSONDecodeError, ValueError) as exc:
        logger.warning("DeepSeek safe_chat_json failed: %s", exc)
        return None
