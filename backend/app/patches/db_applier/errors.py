"""数据库导入领域异常。"""

from __future__ import annotations

from app.core.errors import AppError


class DbApplyError(AppError):
    """数据库导入失败。"""
