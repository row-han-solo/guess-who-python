import asyncio
import random
import time
from dataclasses import dataclass

from app.domain.session import Session


@dataclass
class ChaosError(Exception):
    status_code: int
    error_code: str
    message: str
    retry_after_ms: int


class ChaosService:
    def __init__(self, enabled: bool, window_seconds: int, interval_seconds: int) -> None:
        self._enabled = enabled
        self._window_seconds = window_seconds if window_seconds > 0 else 90
        self._interval_seconds = interval_seconds if interval_seconds > 0 else 240
        self._lock = asyncio.Lock()
        self._rng = random.Random(time.time_ns())

    def is_enabled(self) -> bool:
        return self._enabled

    def enable(self) -> None:
        self._enabled = True

    def disable(self) -> None:
        self._enabled = False

    def get_window_config(self) -> tuple[int, int]:
        return self._window_seconds, self._interval_seconds

    def set_window_config(self, window_seconds: int, interval_seconds: int) -> None:
        if window_seconds > 0:
            self._window_seconds = window_seconds
        if interval_seconds > 0:
            self._interval_seconds = interval_seconds

    def is_in_chaos_window(self, session: Session) -> bool:
        if not self._enabled:
            return False
        if session.chaos_profile.mode != "scheduled":
            return False
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        created = session.created_at
        if created.tzinfo is None:
            from datetime import timezone as tz
            created = created.replace(tzinfo=tz.utc)
        elapsed = (now - created).total_seconds()
        interval_sec = session.chaos_profile.interval_seconds or self._interval_seconds
        window_sec = session.chaos_profile.window_seconds or self._window_seconds
        position = int(elapsed) % int(interval_sec)
        return position < window_sec

    def should_fail(self, session: Session) -> bool:
        if not self._enabled:
            return False
        if not self.is_in_chaos_window(session):
            return False
        return self._rng.random() < 0.6

    def get_chaos_error(self) -> ChaosError:
        roll = self._rng.random()
        retry_ms = 500 + self._rng.randint(0, 2500)
        if roll < 0.35:
            return ChaosError(503, "service_unavailable",
                              "Service temporarily unavailable. The server is experiencing intermittent issues. Retry after the suggested delay.",
                              retry_ms)
        if roll < 0.60:
            return ChaosError(429, "rate_limited",
                              "Too many requests. The server is under heavy load. Back off and retry with exponential delay.",
                              retry_ms)
        if roll < 0.85:
            return ChaosError(500, "internal_server_error",
                              "An unexpected internal error occurred. The server encountered a transient fault. Please retry.",
                              retry_ms)
        return ChaosError(408, "request_timeout",
                          "The request timed out. The server did not respond in time. Consider increasing your timeout and retrying.",
                          retry_ms)
