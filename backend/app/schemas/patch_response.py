"""补丁任务只读 API 响应模型（/api/patches* 的列表 / 任务 / 审计切片）。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.patch import PatchBatch, PatchJobManifest


class PatchJobOut(PatchJobManifest):
    """任务响应体：清单全部字段（含 job.json 扩展键）+ 是否查得到校验报告。"""

    has_validation_report: bool


class PatchJobListOut(BaseModel):
    """分页任务列表。"""

    total: int
    page: int
    page_size: int
    items: list[PatchJobOut]


class PatchBatchListOut(BaseModel):
    """批次聚合列表。"""

    total: int
    items: list[PatchBatch] = Field(default_factory=list)


class JobAuditReport(BaseModel):
    """审计切片指向的批次报告信息。"""

    batch: str | None = None
    generated_at: str | None = None
    path: str


class JobAuditOut(BaseModel):
    """任务字段级审计切片（批次报告按 job 过滤）。

    ``dbc`` / ``sql`` / ``mpq`` 为审计报告原样的自由结构，不逐字段建模。
    """

    job_id: str
    resource_name: str
    model_folder: str | None = None
    report: JobAuditReport
    dbc: list[dict[str, Any]] = Field(default_factory=list)
    sql: dict[str, Any] | None = None
    mpq: dict[str, Any] | None = None
