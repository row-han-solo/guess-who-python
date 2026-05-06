import asyncio
import time
from dataclasses import dataclass, field
from typing import Callable

from fastapi import HTTPException, Request


@dataclass
class _Bucket:
    tokens: float
    last_refill: float
    capacity: int
    refill_rate: int  # tokens per second


class RateLimiter:
    def __init__(self, enabled: bool) -> None:
        self._enabled = enabled
        self._lock = asyncio.Lock()
        self._buckets: dict[str, _Bucket] = {}

    async def allow(self, key: str, capacity: int, refill_rate: int) -> bool:
        if not self._enabled:
            return True
        async with self._lock:
            now = time.monotonic()
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = _Bucket(tokens=float(capacity), last_refill=now, capacity=capacity, refill_rate=refill_rate)
                self._buckets[key] = bucket
            elapsed = now - bucket.last_refill
            added = int(elapsed * bucket.refill_rate)
            if added > 0:
                bucket.tokens = min(bucket.capacity, bucket.tokens + added)
                bucket.last_refill = now
            if bucket.tokens >= 1:
                bucket.tokens -= 1
                return True
            return False

    async def cleanup(self, idle_seconds: float = 600.0) -> None:
        """Evict buckets that have not been touched recently."""
        async with self._lock:
            now = time.monotonic()
            stale = [k for k, b in self._buckets.items() if now - b.last_refill > idle_seconds]
            for k in stale:
                del self._buckets[k]

    def make_dependency(self, capacity: int, refill_rate: int) -> Callable:
        """Return a FastAPI dependency that enforces the token bucket."""
        limiter = self

        async def _dep(request: Request) -> None:
            client_ip = request.client.host if request.client else "unknown"
            key = f"ip:{client_ip}:{request.url.path}"
            if not await limiter.allow(key, capacity, refill_rate):
                raise HTTPException(429, detail={
                    "error": "rate_limit_exceeded",
                    "message": "Too many requests. Please slow down and retry.",
                })

        return _dep

    def make_authed_dependency(self, capacity: int, refill_rate: int) -> Callable:
        """Return a FastAPI dependency that enforces rate limiting keyed on team_id."""
        limiter = self

        async def _dep(request: Request, team_id: str) -> None:
            key = f"team:{team_id}:{request.url.path}"
            if not await limiter.allow(key, capacity, refill_rate):
                raise HTTPException(429, detail={
                    "error": "rate_limit_exceeded",
                    "message": "Too many requests. Please slow down and retry.",
                })

        return _dep
