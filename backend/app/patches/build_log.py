"""构建进度日志与回调注册。

构建过程同时向 stdout（CLI 行为）与可选回调（web 构建日志/进度条）
输出进度；回调状态是包级全局，由 build_mount_patches 在构建开始时注册、
结束时清空。
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class _Callbacks:
    """进程级回调槽位：构建入口注册、结束清空，避免持有外部引用。"""

    log: Callable[[str], None] | None = None
    progress: Callable[[int, int, str | None], None] | None = None
    phase: Callable[[str], None] | None = None


_callbacks = _Callbacks()


def set_callbacks(
    log: Callable[[str], None] | None,
    progress: Callable[[int, int, str | None], None] | None,
    phase: Callable[[str], None] | None,
) -> None:
    """注册本次构建的日志 / 进度 / 阶段回调（仅构建入口调用）。"""
    _callbacks.log, _callbacks.progress, _callbacks.phase = log, progress, phase


def reset_callbacks() -> None:
    """构建结束后清空回调，避免持有外部引用。"""
    _callbacks.log = None
    _callbacks.progress = None
    _callbacks.phase = None


def log(msg: str = "") -> None:
    """构建进度输出：CLI 保持 stdout 流行为，同时转发给回调（如 web 构建日志）。

    进度是面向 CLI 的输出流而非调试信息（``--json`` 时调用方用 redirect_stdout
    把它转到 stderr），因此直接写 stdout 而不走 logging。
    """
    sys.stdout.write(f"{msg}\n")
    if _callbacks.log is not None:
        _callbacks.log(msg)


def progress(current: int, total: int, job_id: str | None = None) -> None:
    """上报构建进度（当前序号 / 总数 / 当前任务 ID）。"""
    if _callbacks.progress is not None:
        _callbacks.progress(current, total, job_id)


def phase(name: str) -> None:
    """上报当前构建阶段。

    与 progress 回调分开：progress 描述「第几个任务」，phase 描述
    「整体处于哪个阶段」（读计划 → 应用 DBC → 生成 SQL → 打包 MPQ …）。
    """
    if _callbacks.phase is not None:
        _callbacks.phase(name)
