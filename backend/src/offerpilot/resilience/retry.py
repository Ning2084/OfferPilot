from __future__ import annotations

import asyncio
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
