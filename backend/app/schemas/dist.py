"""分发站响应模型（/api/dist* 的 DTO 单一真相源，字段与前端 shared/dist.ts 镜像）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.patch import BatchMode


class DistBatchMetaOut(BaseModel):
    """一个分发批次摘要。"""

    batch: str
    obfuscation: str | None = None
    generated_at: str | None = None
    mount_count: int | None = None
    file_count: int | None = None
    patch_number: int | None = None
    patch_file: str | None = None
    size_bytes: int | None = None
    md5: str | None = None
    sha256: str | None = None
    has_mpq: bool = False
    has_changelog: bool = False


class DistAdminBatchesOut(BaseModel):
    """admin 视角批次清单（含未上架目录与孤儿目录）。"""

    batches: list[DistBatchMetaOut] = Field(default_factory=list)
    orphans: list[str] = Field(default_factory=list)


class DistFileMeta(BaseModel):
    """树中文件节点元数据（MPQ 带哈希与补丁号，readme 仅大小）。"""

    size_bytes: int
    md5: str | None = None
    sha256: str | None = None
    patch_number: int | None = None


class DistTreeNodeOut(BaseModel):
    """玩家下载树节点（形状与旧分发站 /api/dist/tree 一致）。"""

    name: str
    path: str
    type: Literal["dir", "file"]
    meta: DistBatchMetaOut | DistFileMeta | None = None
    children: list[DistTreeNodeOut] = Field(default_factory=list)


class DistChangelogOut(BaseModel):
    """批次玩家公告（Markdown 正文）。"""

    batch: str
    changelog: str


class DistBatchDeleteOut(BaseModel):
    """批次下线结果。"""

    batch: str
    existed: bool
    freed_bytes: int


class DistMetaUpdateRequest(BaseModel):
    """更新批次元数据请求。"""

    changelog: str | None = None
    mount_count: int | None = Field(None, ge=0)
    file_count: int | None = Field(None, ge=0)
    generated_at: str | None = None


class DistDebugBatch(BaseModel):
    """调试补丁批次摘要（workspace/mpq 构建产物，供测试者下载）。"""

    batch: str
    generated_at: str | None = None
    mount_count: int | None = None
    file_count: int | None = None
    has_mpq: bool
    size_bytes: int
    mode: BatchMode | None = None


class DistDebugBatchesOut(BaseModel):
    """调试补丁批次清单。"""

    batches: list[DistDebugBatch]
