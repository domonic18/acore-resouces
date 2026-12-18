"""DBC 合并错误类型。"""

from __future__ import annotations

from app.core.errors import AppError


class DbcMergeError(AppError):
    """DBC 合并失败（表无法装载 / 缺 schema 无法补行 / 合并后仍缺客户端行）。"""
