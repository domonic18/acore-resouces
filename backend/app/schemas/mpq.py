"""MPQ 档案查看 API 响应模型（/api/mpq*）。"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.patch import BatchMode


class MpqArchiveItem(BaseModel):
    """workspace/mpq 或 workspace/dist 下的一个 MPQ 档案。"""

    name: str
    batch: str
    source: Literal["mpq", "dist"]
    rel_path: str
    abs_path: str
    size: int
    mtime: str
    obfuscation: str | None = None
    file_count: int | None = None
    has_manifest: bool
    has_changelog: bool
    published: bool
    mode: BatchMode | None = None


class MpqArchiveListOut(BaseModel):
    """全部 MPQ 档案（按 mtime 降序）。"""

    total: int
    items: list[MpqArchiveItem]


class MpqArchiveDeleteOut(BaseModel):
    """删除档案的结果与受影响任务。"""

    deleted: str
    batch: str
    source: Literal["mpq", "dist"]
    size_bytes: int
    reset_jobs: list[str]


class MpqObfuscateOut(BaseModel):
    """档案 basic 混淆的结果。"""

    rel_path: str
    obfuscation: Literal["basic"]
    obfuscated_at: str


class MpqDirEntry(BaseModel):
    """层级树中的目录节点（不区分大小写排序，目录在前）。"""

    name: str
    path: str
    type: Literal["dir"]
    file_count: int


class MpqFileEntry(BaseModel):
    """层级树 / 搜索结果中的文件节点。"""

    name: str
    path: str
    type: Literal["file"]
    size: int | None = None
    kind: str | None = None


MpqEntry = Annotated[MpqDirEntry | MpqFileEntry, Field(discriminator="type")]


class MpqFilesOut(BaseModel):
    """档案内容清单：prefix 模式带 ``prefix``，search 模式带 ``truncated``。

    路由以 ``exclude_unset`` 序列化；``archive_info`` 在 mpqcli info 失败时缺省。
    """

    archive: str
    rel_path: str
    source: str
    obfuscation: str | None = None
    total_files: int
    entries: list[MpqEntry]
    prefix: str | None = None
    truncated: bool | None = None
    archive_info: dict[str, str] | None = None


class MpqChangelogOut(BaseModel):
    """批次变更日志（changelog.md 正文）。"""

    archive: str
    batch: str
    content: str


class MpqFilePreviewOut(BaseModel):
    """单文件内容预览；按 kind 附带 content / preview_url / download_url。

    路由以 ``exclude_unset`` 序列化：条件字段缺省即不输出。
    """

    kind: Literal["text", "blp", "dbc", "binary"]
    path: str
    size: int
    cache_path: str | None
    cache_abs_path: str | None
    content: str | None = None
    preview_url: str | None = None
    download_url: str | None = None
