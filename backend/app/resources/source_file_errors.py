"""sources 目录条目删除 / 重命名的领域异常。"""

from __future__ import annotations

from app.core.errors import AppError


class SourceFileError(AppError):
    """sources 文件操作失败的领域异常基类。"""


class SourceFileNotFoundError(SourceFileError):
    """目标路径不存在。"""


class SourceFileForbiddenError(SourceFileError):
    """路径越界或含符号链接。"""


class SourceFileNameInvalidError(SourceFileError):
    """新名称不合法。"""


class SourceFileConflictError(SourceFileError):
    """目标类型规则禁止、目标已存在或被引用但未确认；``reason`` 供前端区分。"""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
