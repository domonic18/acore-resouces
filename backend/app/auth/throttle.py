"""登录失败限流（进程内，按用户名计数）。

按用户名而不按来源 IP：公网入口经 frp http 代理转发，后端看到的来源 IP 恒为
127.0.0.1，按 IP 限流会把所有玩家算作同一来源、一次攻击锁死全员登录。
单实例部署，计数放内存即可；重启清零是可接受的代价。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

DEFAULT_MAX_FAILURES = 10
DEFAULT_WINDOW_SECONDS = 300.0


class LoginThrottledError(Exception):
    """该用户名失败次数达到上限；retry_after 为距恢复的秒数。"""

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"尝试次数过多，请 {max(retry_after, 1)} 秒后再试")
        self.retry_after = retry_after


class LoginThrottle:
    """滑动窗口失败计数：check 放行、record_failure 记一次、reset 清零。"""

    def __init__(
        self,
        *,
        max_failures: int = DEFAULT_MAX_FAILURES,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_failures = max_failures
        self._window_seconds = window_seconds
        self._clock = clock
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def check(self, username: str) -> None:
        """失败次数达到上限时抛 LoginThrottledError。"""
        key = self._key(username)
        with self._lock:
            recent = self._recent(key)
            if len(recent) >= self._max_failures:
                retry_after = int(self._window_seconds - (self._clock() - recent[0])) + 1
                raise LoginThrottledError(retry_after)

    def record_failure(self, username: str) -> None:
        """记一次登录失败。"""
        with self._lock:
            self._failures.setdefault(self._key(username), []).append(self._clock())

    def reset(self, username: str) -> None:
        """登录成功后清空该用户的失败记录。"""
        with self._lock:
            self._failures.pop(self._key(username), None)

    def _recent(self, key: str) -> list[float]:
        now = self._clock()
        cutoff = now - self._window_seconds
        recent = [t for t in self._failures.get(key, []) if t > cutoff]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent

    @staticmethod
    def _key(username: str) -> str:
        return username.strip().casefold()


login_throttle = LoginThrottle()
