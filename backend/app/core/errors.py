"""领域异常基类。"""

from __future__ import annotations


class AppError(RuntimeError):
    """所有领域自定义异常的公共基类。"""
