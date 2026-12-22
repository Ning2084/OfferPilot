from __future__ import annotations

import time
from typing import Literal

import redis

from offerpilot.config import get_settings

CircuitState = Literal["closed", "open", "half_open"]


class CircuitBreaker:
    def __init__(self, name: str = "default") -> None:
        self.name = name
        self.settings = get_settings()
        self._memory: dict[str, list[float]] = {}
        self._open_until: dict[str, float] = {}
        try:
            self._redis = redis.Redis.from_url(self.settings.redis_url, decode_responses=True)
            self._redis.ping()
            self._use_redis = True
        except Exception:
            self._redis = None
            self._use_redis = False

    def _key(self, tool: str) -> str:
        return f"cb:{self.name}:{tool}"

    def state(self, tool: str) -> CircuitState:
        now = time.time()
        open_until = self._get_open_until(tool)
        if open_until is None:
            return "closed"
        if now < open_until:
            return "open"
        return "half_open"

    def allow(self, tool: str) -> bool:
        st = self.state(tool)
        if st == "open":
            return False
        if st == "half_open":
            # SOP: 半开放仅放行 1 个探测请求
            if self._probe_taken(tool):
                return False
            self._mark_probe(tool)
        return True

    def record_success(self, tool: str) -> None:
        self._clear(tool)

    def record_failure(self, tool: str) -> None:
        now = time.time()
        window = self.settings.circuit_window_sec
        fails = [t for t in self._get_fails(tool) if now - t <= window]
        fails.append(now)
        self._set_fails(tool, fails)
        if len(fails) >= self.settings.circuit_fail_threshold:
            self._set_open_until(tool, now + self.settings.circuit_open_sec)

    def _get_fails(self, tool: str) -> list[float]:
        if self._use_redis and self._redis is not None:
            raw = self._redis.lrange(self._key(tool), 0, -1)
            return [float(x) for x in raw]
        return list(self._memory.get(tool, []))

    def _set_fails(self, tool: str, fails: list[float]) -> None:
        if self._use_redis and self._redis is not None:
            key = self._key(tool)
            pipe = self._redis.pipeline()
            pipe.delete(key)
            if fails:
                pipe.rpush(key, *[str(x) for x in fails])
                pipe.expire(key, self.settings.circuit_window_sec * 2)
            pipe.execute()
        else:
            self._memory[tool] = fails

    def _get_open_until(self, tool: str) -> float | None:
        if self._use_redis and self._redis is not None:
            val = self._redis.get(f"{self._key(tool)}:open")
            return float(val) if val else None
        return self._open_until.get(tool)

    def _set_open_until(self, tool: str, until: float) -> None:
        # reset half-open probe so next open→half_open cycle gets one new probe
        if self._use_redis and self._redis is not None:
            self._redis.setex(
                f"{self._key(tool)}:open",
                self.settings.circuit_open_sec,
                str(until),
            )
            self._redis.delete(self._probe_key(tool))
        else:
            self._open_until[tool] = until
            self._open_until.pop(f"{tool}:probe", None)

    def _probe_key(self, tool: str) -> str:
        return f"{self._key(tool)}:probe"

    def _probe_taken(self, tool: str) -> bool:
        if self._use_redis and self._redis is not None:
            return bool(self._redis.get(self._probe_key(tool)))
        return bool(self._open_until.get(f"{tool}:probe"))

    def _mark_probe(self, tool: str) -> None:
        if self._use_redis and self._redis is not None:
            self._redis.setex(self._probe_key(tool), self.settings.circuit_open_sec, "1")
        else:
            self._open_until[f"{tool}:probe"] = time.time()

    def _clear(self, tool: str) -> None:
        if self._use_redis and self._redis is not None:
            self._redis.delete(self._key(tool), f"{self._key(tool)}:open", self._probe_key(tool))
        self._memory.pop(tool, None)
        self._open_until.pop(tool, None)
        self._open_until.pop(f"{tool}:probe", None)

    def snapshot(self, tool: str) -> dict:
        return {
            "tool": tool,
            "state": self.state(tool),
            "backend": "redis" if self._use_redis else "memory",
            "fail_threshold": self.settings.circuit_fail_threshold,
            "window_sec": self.settings.circuit_window_sec,
            "open_sec": self.settings.circuit_open_sec,
        }


circuit_breaker = CircuitBreaker("tools")
