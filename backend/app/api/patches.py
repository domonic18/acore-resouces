"""补丁任务 REST API 路由（只读：任务 / 批次 / 预览 / 报告 / 计划 / 产物 / 审计）。

补丁制作（创建任务 / 构建 / 发布 / 清理 / 任务增删）统一由 Agent 经 CLI 执行，
HTTP 面不暴露写接口。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.audit.compare import compare_batches
from app.audit.mount_view import build_patch_preview
from app.audit.patch import load_audit_by_job
from app.audit.reports import (
    load_validation_report_by_batch,
    load_validation_report_by_job,
)
from app.patches.artifacts import load_job_artifacts
from app.patches.batches import list_patch_batches
from app.patches.exporter import (
    SUPPORTED_PATCH_RESOURCE_TYPES,
    get_patch_job,
    has_validation_report,
    list_patch_jobs,
)
from app.patches.mount_builder import MountPatchBuilderError
from app.patches.plans import build_live_plans, load_stored_plans
from app.resources.store import load_resource
from app.schemas.patch import (
    BatchCompareResultOut,
    JobArtifactsOut,
    JobPlansOut,
    MountPatchPreviewOut,
    PatchJobManifest,
    PatchJobStatus,
    ValidationReportOut,
)
from app.schemas.patch_response import (
    JobAuditOut,
    PatchBatchListOut,
    PatchJobListOut,
    PatchJobOut,
)

router = APIRouter(prefix="/api/patches", tags=["patches"])


def _job_payload(manifest: PatchJobManifest) -> PatchJobOut:
    """任务响应体：清单字段 + 是否查得到校验报告。"""
    payload = manifest.model_dump(exclude_none=False)
    payload["has_validation_report"] = has_validation_report(manifest)
    return PatchJobOut.model_validate(payload)


@router.get("", response_model=PatchJobListOut)
def list_jobs(
    resource_type: str | None = Query(None, description="资源类型"),
    resource_id: int | None = Query(None, description="资源 ID"),
    status: PatchJobStatus | None = Query(None, description="任务状态"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
) -> PatchJobListOut:
    """分页列出补丁任务。"""
    return PatchJobListOut.model_validate(
        list_patch_jobs(
            resource_type=resource_type,
            resource_id=resource_id,
            status=status,
            page=page,
            page_size=page_size,
        )
    )


@router.get("/batches", response_model=PatchBatchListOut)
def list_batches(
    status: PatchJobStatus | None = Query(None, description="批次聚合状态"),
) -> PatchBatchListOut:
    """按导出批次（MPQ 构建批次）聚合列出补丁任务。"""
    items = list_patch_batches(status=status)
    return PatchBatchListOut(total=len(items), items=items)


@router.get("/batches/{batch_id}/compare", response_model=BatchCompareResultOut)
def compare_batch(
    batch_id: str,
    against: str = Query(..., description="对比的目标批次"),
) -> BatchCompareResultOut:
    """任选两批次产物对比（基于审计报告的文件清单 + 任务集合）。"""
    try:
        return compare_batches(batch_id, against)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/preview/{resource_type}/{resource_id}", response_model=MountPatchPreviewOut)
def preview_patch(resource_type: str, resource_id: int) -> MountPatchPreviewOut:
    """补丁预览（所见即所得）。

    纯读：在创建补丁任务之前计算「这次构建会往 DBC/SQL 写入什么」，
    并列出关联不一致、ID 冲突、资源缺失等问题，不落盘。
    """
    if resource_type not in SUPPORTED_PATCH_RESOURCE_TYPES:
        raise HTTPException(
            400,
            f"补丁任务仅支持 {'、'.join(SUPPORTED_PATCH_RESOURCE_TYPES)} 类型",
        )
    resource = load_resource(resource_type, resource_id)
    if resource is None:
        raise HTTPException(404, f"未找到 {resource_type} ID={resource_id}")
    return build_patch_preview(resource)


@router.get("/reports/{batch}/validation-report", response_model=ValidationReportOut)
def get_batch_validation_report(batch: str) -> ValidationReportOut:
    """按批次读取校验报告。"""
    try:
        return load_validation_report_by_batch(batch)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/jobs/{job_id}/validation-report", response_model=ValidationReportOut)
def get_job_validation_report(job_id: str) -> ValidationReportOut:
    """按任务读取校验报告切片。"""
    try:
        return load_validation_report_by_job(job_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/jobs/{job_id}/plans", response_model=JobPlansOut)
def get_job_plans(
    job_id: str,
    source: str = Query(
        "stored", pattern="^(stored|live)$", description="读 dry-run 落盘计划或现场重算"
    ),
) -> JobPlansOut:
    """读取补丁任务的 DBC/SQL 生成计划。"""
    try:
        if source == "live":
            return build_live_plans(job_id)
        return load_stored_plans(job_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except MountPatchBuilderError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/jobs/{job_id}/artifacts", response_model=JobArtifactsOut)
def get_job_artifacts(job_id: str) -> JobArtifactsOut:
    """读取补丁任务的产物清单（含可下载链接）。"""
    try:
        return load_job_artifacts(job_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/{job_id}", response_model=PatchJobOut)
def get_job(job_id: str) -> PatchJobOut:
    """获取单个补丁任务详情。"""
    manifest = get_patch_job(job_id)
    if manifest is None:
        raise HTTPException(404, f"任务 {job_id} 不存在")
    return _job_payload(manifest)


@router.get("/{job_id}/audit", response_model=JobAuditOut)
def get_job_audit(job_id: str) -> JobAuditOut:
    """获取任务的字段级审计切片（批次报告按 job 过滤）。"""
    try:
        return JobAuditOut.model_validate(load_audit_by_job(job_id))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
