"""Tests for llm_guard (no network, no Gemini, no web framework needed)."""

import pytest

from llm_guard import (
    BlockedByGuard,
    QuotaGuard,
    call_with_retries,
    is_transient,
)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def classify(error):
    return "quota_exceeded" if "429" in str(error) else "provider_error"


# ---------- QuotaGuard ----------

def test_guard_allows_calls_under_the_per_minute_cap():
    guard = QuotaGuard(max_calls_per_minute=3, base_cooldown=60, clock=Clock())
    assert [guard.acquire() for _ in range(3)] == [None, None, None]


def test_guard_blocks_over_the_cap_then_recovers_after_a_minute():
    clock = Clock()
    guard = QuotaGuard(max_calls_per_minute=2, base_cooldown=60, clock=clock)
    guard.acquire()
    guard.acquire()
    assert guard.acquire() == "local_rate_limit"
    clock.now += 61
    assert guard.acquire() is None


def test_quota_error_starts_a_cooldown_that_doubles_on_repeat():
    clock = Clock()
    guard = QuotaGuard(max_calls_per_minute=10, base_cooldown=60, clock=clock)

    assert guard.record_quota_error() == 60
    assert guard.acquire() == "cooldown"
    assert guard.seconds_until_ready() == 60

    clock.now += 61
    assert guard.acquire() is None
    assert guard.record_quota_error() == 120


def test_cooldown_is_capped_and_success_resets_it():
    guard = QuotaGuard(
        max_calls_per_minute=10, base_cooldown=60, max_cooldown=100, clock=Clock()
    )
    guard.record_quota_error()
    assert guard.record_quota_error() == 100  # capped, not 120
    guard.record_success()
    assert guard.record_quota_error() == 60


def test_zero_cap_means_no_local_limit():
    guard = QuotaGuard(max_calls_per_minute=0, base_cooldown=60, clock=Clock())
    assert all(guard.acquire() is None for _ in range(50))


# ---------- retries ----------

def test_transient_error_is_retried_once_then_succeeds():
    calls, sleeps = [], []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("503 Service Unavailable")
        return "ok"

    result = call_with_retries(
        flaky, classify, max_retries=1, backoff=2, sleep=sleeps.append
    )
    assert result == "ok" and len(calls) == 2 and sleeps == [2]


def test_quota_error_is_never_retried():
    calls = []

    def quota():
        calls.append(1)
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    with pytest.raises(RuntimeError):
        call_with_retries(quota, classify, max_retries=3, sleep=lambda s: None)
    assert len(calls) == 1


def test_non_transient_error_is_not_retried():
    calls = []

    def bad_request():
        calls.append(1)
        raise ValueError("400 invalid API key")

    with pytest.raises(ValueError):
        call_with_retries(bad_request, classify, max_retries=3, sleep=lambda s: None)
    assert len(calls) == 1


def test_retries_stop_at_the_limit():
    calls = []

    def always_down():
        calls.append(1)
        raise RuntimeError("503 unavailable")

    with pytest.raises(RuntimeError):
        call_with_retries(always_down, classify, max_retries=2, sleep=lambda s: None)
    assert len(calls) == 3


def test_blocked_guard_prevents_the_call():
    calls = []
    with pytest.raises(BlockedByGuard) as info:
        call_with_retries(
            lambda: calls.append(1),
            classify,
            on_attempt=lambda: "cooldown",
            sleep=lambda s: None,
        )
    assert info.value.reason == "cooldown" and calls == []


def test_each_retry_asks_the_guard_again():
    asked = []

    def flaky():
        raise RuntimeError("timed out")

    def on_attempt():
        asked.append(1)
        return None

    with pytest.raises(RuntimeError):
        call_with_retries(
            flaky, classify, on_attempt=on_attempt, max_retries=1, sleep=lambda s: None
        )
    assert len(asked) == 2


def test_is_transient_examples():
    assert is_transient(RuntimeError("504 Gateway Timeout"))
    assert is_transient(TimeoutError("anything"))
    assert not is_transient(ValueError("400 invalid argument"))
