"""LoginThrottle 滑动窗口限流：按用户名计数、窗口过期、retry_after、成功清零。"""

from __future__ import annotations

import pytest

from app.services.login_throttle import (
    DEFAULT_MAX_FAILURES,
    DEFAULT_WINDOW_SECONDS,
    LoginThrottle,
    LoginThrottledError,
)


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def throttle(clock: FakeClock) -> LoginThrottle:
    return LoginThrottle(clock=clock)


def test_check_passes_until_limit(throttle: LoginThrottle) -> None:
    for _ in range(DEFAULT_MAX_FAILURES - 1):
        throttle.record_failure("admin")
        throttle.check("admin")


def test_check_raises_with_retry_after_countdown(throttle: LoginThrottle, clock: FakeClock) -> None:
    for _ in range(DEFAULT_MAX_FAILURES):
        throttle.record_failure("admin")
        clock.advance(1)
    with pytest.raises(LoginThrottledError) as exc_info:
        throttle.check("admin")
    # 首次失败在 10 秒前（10 次 × 每次 1s）：retry_after = 窗口剩余秒数向上取整
    assert exc_info.value.retry_after == int(DEFAULT_WINDOW_SECONDS - DEFAULT_MAX_FAILURES) + 1


def test_failures_slide_out_of_window(throttle: LoginThrottle, clock: FakeClock) -> None:
    """窗口是一个滑动区间：最早的失败过期后，剩余次数低于上限即放行。"""
    for _ in range(6):
        throttle.record_failure("admin")
    clock.advance(200)
    for _ in range(4):
        throttle.record_failure("admin")
    with pytest.raises(LoginThrottledError):
        throttle.check("admin")
    clock.advance(DEFAULT_WINDOW_SECONDS - 200 + 1)
    throttle.check("admin")
    for _ in range(6):
        throttle.record_failure("admin")
    with pytest.raises(LoginThrottledError):
        throttle.check("admin")


def test_reset_clears_failures(throttle: LoginThrottle) -> None:
    for _ in range(DEFAULT_MAX_FAILURES):
        throttle.record_failure("admin")
    throttle.reset("admin")
    throttle.check("admin")
    throttle.reset("never-recorded")  # 未知用户名 reset 无副作用


def test_counts_are_per_username_and_case_insensitive(throttle: LoginThrottle) -> None:
    """限流键 = 用户名 casefold + strip，与登录的大小写不敏感查找一致；不影响他人。"""
    for _ in range(DEFAULT_MAX_FAILURES):
        throttle.record_failure("  Admin ")
    with pytest.raises(LoginThrottledError):
        throttle.check("ADMIN")
    throttle.check("someone-else")
