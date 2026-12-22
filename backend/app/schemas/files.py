"""文件系统目录树 API 响应模型（/api/files/tree*）与资源目录删除 / 重命名契约。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class FileTreeNodeOut(BaseModel):
    """目录树节点。

    路由以 ``exclude_unset`` 序列化：``children`` 仅目录未达深度上限时存在，
    ``truncated`` 仅子项被截断时存在，两者缺省即不输出。
    """

    name: str
    path: str
    type: Literal["directory", "file"]
    children: list[FileTreeNodeOut] | None = None
    truncated: bool = False


class FileRefOut(BaseModel):
    """引用某个 sources 路径的资源及其引用方式。

    kind：``model_folder`` 资源模型目录（含变装原生 display 目录）、``model_name``
    CreatureModelData 模型文件、``texture_variation`` 贴图替换槽、``icon`` 官方图标。
    """

    resource_type: str
    resource_id: int
    resource_name: str | None = None
    kind: Literal["model_folder", "model_name", "texture_variation", "icon"]
    field: str | None = None


class FileImpactOut(BaseModel):
    """删除 / 重命名前的目标影响：引用清单与两条规则各自的允许态。"""

    path: str
    name: str
    type: Literal["directory", "file"]
    references: list[FileRefOut]
    rename_allowed: bool
    rename_block_reason: str | None = None
    delete_allowed: bool
    delete_block_reason: str | None = None


class FileRenameRequest(BaseModel):
    """重命名请求：目标路径与新名称（仅名称，不含路径分隔符）。"""

    path: str = Field(min_length=1)
    new_name: str = Field(min_length=1, max_length=255)


class FileUpdateFailureOut(BaseModel):
    """磁盘改名成功但 YAML 引用改写失败的单条资源。"""

    resource_type: str
    resource_id: int
    error: str


class FileRenameResultOut(BaseModel):
    """重命名结果：新路径、已同步的资源引用与改写失败的资源。"""

    old_path: str
    new_path: str
    updated: list[FileRefOut]
    failed: list[FileUpdateFailureOut]


class FileDeleteRequest(BaseModel):
    """删除请求：``acknowledge`` 表示已知悉引用清单仍要移入回收站。"""

    path: str = Field(min_length=1)
    acknowledge: bool = False


class FileDeleteResultOut(BaseModel):
    """删除结果：原路径与回收站内的工作区相对路径。"""

    path: str
    trash_path: str
