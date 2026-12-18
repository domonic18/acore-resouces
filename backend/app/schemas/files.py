"""文件树 API 响应模型（/api/files/tree*）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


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
