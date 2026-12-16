from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


async def with_retry(
    fn: Callable[[], Awaitable[T]],
    *,
    retries: int = 3,
    base_delay: float = 0.4,
    retry_on: tuple[type[Exception], ...] = (TimeoutError, ConnectionError, OSError),
) -> T:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return await fn()
        except retry_on as exc:
            last = exc
            if attempt >= retries:
                break
            await asyncio.sleep(base_delay * (2**attempt))
    assert last is not None
    raise last


def with_retry_sync(
    fn: Callable[[], T],
    *,
    retries: int = 2,
    base_delay: float = 0.35,
    retry_on: tuple[type[Exception], ...] = (TimeoutError, ConnectionError, OSError),
) -> tuple[T | None, list[dict]]:
    """Sync retry for tool execution. Returns (result|None, attempt_log)."""
    attempts: list[dict] = []
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        try:
            result = fn()
            attempts.append(
                {
                    "attempt": attempt + 1,
                    "ok": True,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
            )
            return result, attempts
        except retry_on as exc:
            last_exc = exc
            attempts.append(
                {
                    "attempt": attempt + 1,
                    "ok": False,
                    "error": type(exc).__name__,
                    "msg": str(exc)[:200],
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
            )
            if attempt >= retries:
                break
            time.sleep(base_delay * (2**attempt))
        except Exception as exc:  # noqa: BLE001 — non-retryable
            attempts.append(
                {
                    "attempt": attempt + 1,
                    "ok": False,
                    "error": type(exc).__name__,
                    "msg": str(exc)[:200],
                    "retryable": False,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
            )
            raise
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("with_retry_sync failed without exception")
