"""Wowhead 查询异常。"""

from __future__ import annotations

from app.core.errors import AppError


class WowheadSearchError(AppError):
    """Wowhead 页面获取或解析失败。"""
