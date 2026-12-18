"""补丁构建运行态（锁 / 状态快照 / 日志缓冲 / 进度）。

后台运行器 build_runner 写入这些全局状态；patch_exporter（删除任务守卫）与
workspace_cleaner（清理守卫）只读 ``is_build_running()``——独立于
build_runner 后，这些服务不必为读一个运行标志导入整个构建入口，解除
build_runner → mount_patch_builder → patch_exporter/workspace_cleaner → build_runner
的导入环。
"""

from __future__ import annotations

import threading
from collections import deque
from typing import Any

# 锁在 start_build 获取、由 run_build 的 finally 释放
lock = threading.Lock()

status: dict[str, Any] = {
    "running": False,
    "started_at": None,
    "finished_at": None,
    "result": None,
    "error": None,
}

LOG_MAX_LINES = 500
log_buffer: deque[dict[str, Any]] = deque(maxlen=LOG_MAX_LINES)
log_seq = 0
progress: dict[str, Any] = {
    "current": 0,
    "total": 0,
    "current_job": None,
    "phase": None,
    "phase_label": None,
}


def is_build_running() -> bool:
    """当前是否有构建任务在执行。"""
    return bool(status.get("running"))
