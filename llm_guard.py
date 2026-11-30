"""Protection for the free Gemini quota (standard library only).

Small pieces, all in memory and thread-safe:

  QuotaGuard      stops calling Gemini for a while after a 429, and caps how
                  many calls we make per minute ourselves.
  call_with_retries
                  retries temporary failures (timeouts, 5xx, dropped
                  connections) with a short backoff, but never retries a
                  quota error: that would only burn more quota.

State lives in the process. That is fine for the single backend worker this
project runs; with several workers each would keep its own counters.
"""

import os
import threading
import time
from collections import deque
from typing import Callable, Optional


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


class QuotaGuard:
    """Decides whether we may call the model right now."""

    def __init__(
        self,
        max_calls_per_minute: Optional[int] = None,
        base_cooldown: Optional[int] = None,
        max_cooldown: int = 3600,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.max_per_minute = (
            _env_int("GEMINI_MAX_CALLS_PER_MINUTE", 5)
            if max_calls_per_minute is None
            else max_calls_per_minute
        )
        self.base_cooldown = (
            _env_int("GEMINI_QUOTA_COOLDOWN_SECONDS", 60)
            if base_cooldown is None
            else base_cooldown
        )
        self.max_cooldown = max_cooldown
        self._clock = clock
        self._lock = threading.Lock()
        self._calls = deque()          # timestamps of calls in the last minute
        self._blocked_until = 0.0
        self._consecutive_quota_errors = 0

    def acquire(self) -> Optional[str]:
        """Reserve one call. Returns None if allowed, else the reason why not."""
        now = self._clock()
        with self._lock:
            if now < self._blocked_until:
                return "cooldown"

            while self._calls and now - self._calls[0] >= 60:
                self._calls.popleft()

            if self.max_per_minute > 0 and len(self._calls) >= self.max_per_minute:
                return "local_rate_limit"

            self._calls.append(now)
            return None

    def record_success(self):
        with self._lock:
            self._consecutive_quota_errors = 0

    def record_quota_error(self):
        """Back off after a 429. Each repeat doubles the pause (up to 1 hour),
        which also covers the daily limit without hammering the API."""
        with self._lock:
            self._consecutive_quota_errors += 1
            pause = min(
                self.base_cooldown * 2 ** (self._consecutive_quota_errors - 1),
                self.max_cooldown,
            )
            self._blocked_until = self._clock() + pause
            return pause

    def seconds_until_ready(self) -> int:
        with self._lock:
            return max(0, int(self._blocked_until - self._clock() + 0.999))


_TRANSIENT_HINTS = (
    "500", "502", "503", "504",
    "internal error", "unavailable", "overloaded", "bad gateway",
    "gateway timeout", "connection reset", "connection aborted",
    "temporarily", "timed out", "timeout", "deadline exceeded",
)


def is_transient(error: Exception) -> bool:
    """True for failures that are worth one more try."""
    text = str(error).lower()
    name = type(error).__name__.lower()
    return "timeout" in name or any(hint in text for hint in _TRANSIENT_HINTS)


def call_with_retries(
    func: Callable[[], object],
    classify: Callable[[Exception], str],
    on_attempt: Optional[Callable[[], Optional[str]]] = None,
    max_retries: Optional[int] = None,
    backoff: Optional[float] = None,
    sleep: Callable[[float], None] = time.sleep,
):
    """Run func(), retrying temporary failures.

    on_attempt is called before every real call; if it returns a reason
    string (the guard said no) we stop at once and raise BlockedByGuard.
    A quota error is raised immediately and never retried.
    """
    retries = _env_int("GEMINI_RETRIES", 1) if max_retries is None else max_retries
    if backoff is None:
        backoff = float(os.getenv("GEMINI_RETRY_BACKOFF_SECONDS", "1"))

    attempt = 0
    while True:
        if on_attempt is not None:
            reason = on_attempt()
            if reason:
                raise BlockedByGuard(reason)
        try:
            return func()
        except Exception as error:
            if classify(error) == "quota_exceeded":
                raise
            if attempt >= retries or not is_transient(error):
                raise
            sleep(backoff * 2 ** attempt)
            attempt += 1


class BlockedByGuard(Exception):
    """We chose not to call the model (cooldown or local per-minute cap)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason
