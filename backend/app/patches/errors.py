"""补丁构建 / 发布共享错误类型。

下沉到低层模块，供 exporter、publisher、superseded、preservation 等
与 mount_builder 包无循环依赖的模块直接引用。
"""

from __future__ import annotations

from app.core.errors import AppError


class MountPatchBuilderError(AppError):
    """坐骑补丁构建过程中的通用错误。"""

    def __init__(self, message: str, job_ids: list[str] | None = None) -> None:
        super().__init__(message)
        # 构建失败时，把本次涉及的任务 ID 带出来，便于调用方把任务标记为 failed
        self.job_ids = job_ids or []


class DbcConflictError(MountPatchBuilderError):
    """检测到 DBC 记录 ID 冲突。"""


class ReleasePreflightError(MountPatchBuilderError):
    """发布预检未通过（尚未改动任何文件）。

    Attributes:
        shrink: 现役补丁里有、但 YAML 状态已不在发布阵容的 job id 列表；
            为空表示非收缩类预检失败。
    """

    def __init__(self, message: str, *, shrink: list[str] | None = None) -> None:
        super().__init__(message)
        self.shrink = list(shrink or [])


class PatchPublisherError(Exception):
    """补丁发布过程中的通用错误。"""
