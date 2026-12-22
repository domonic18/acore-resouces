"""补丁任务（job.json）的创建、查询、状态更新与删除。"""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.patches.exporter.templates import SUPPORTED_PATCH_RESOURCE_TYPES
from app.patches.store import (
    find_batch_for_job,
    is_job_id,
    normalize_job_status,
    read_job,
    write_job,
)
from app.resources.repository import resource_slug
from app.resources.store import load_resource
from app.schemas.patch import PatchJobManifest
from app.schemas.resource import Resource


def _ensure_dir(path: Path) -> None:
    """确保目录存在。"""
    path.mkdir(parents=True, exist_ok=True)


def _build_job_id(resource: Resource) -> str:
    """生成固定任务 ID，仅按资源类型与 ID 命名，避免重复目录。"""
    return f"{resource.resource_type}_{resource.id:04d}"


def _display_fields(resource: Resource) -> tuple[str, str]:
    """Manifest 展示快照 (resource_name, resource_model_folder)。

    变装原生 display 款没有模型目录，目录位回落短名，保证快照字段非空。
    """
    slug = resource_slug(resource)
    return resource.official_db.name or slug, slug


def resolve_patch_resource(resource_type: str, resource_id: int) -> Resource:
    """加载并校验补丁任务的目标资源。

    Args:
        resource_type: 资源类型，如 mount。
        resource_id: 资源 ID。

    Returns:
        目标资源。

    Raises:
        ValueError: 资源不存在、类型不匹配或类型不在补丁支持范围。
    """
    resource = load_resource(resource_type, resource_id)
    if resource is None:
        raise ValueError(f"未找到 {resource_type} ID={resource_id}")
    if resource.resource_type != resource_type:
        raise ValueError(f"资源类型不匹配：期望 {resource_type}，实际 {resource.resource_type}")
    if resource.resource_type not in SUPPORTED_PATCH_RESOURCE_TYPES:
        raise ValueError(
            f"补丁任务仅支持 {'、'.join(SUPPORTED_PATCH_RESOURCE_TYPES)}，"
            f"当前类型 {resource.resource_type}"
        )
    return resource


def create_patch_job(resource_type: str, resource_id: int) -> PatchJobManifest:
    """为单个资源创建补丁任务。

    任务目录仅写入 job.json 元数据；资源定义以 data/resources/ 下的
    YAML 为唯一真相源，构建阶段现场读取。

    Args:
        resource_type: 资源类型，如 mount。
        resource_id: 资源 ID。

    Returns:
        补丁任务 manifest。

    Raises:
        ValueError: 资源不存在或类型不匹配。
    """
    resource = resolve_patch_resource(resource_type, resource_id)

    job_id = _build_job_id(resource)
    job_dir = settings.patch_jobs_dir / job_id
    resource_name, model_folder = _display_fields(resource)

    # 已存在的任务：保留构建状态与产物登记，只刷新资源快照字段。
    # 早期实现是无条件 rmtree 重建，导致对一只**已经构建过**的坐骑再次
    # 「创建补丁任务」会把 status 从 generated 退回 requested、清空
    # artifacts 里的产物路径——产物还在磁盘上，但登记丢了，审查步骤
    # 就再也读不到校验报告。
    # 没有 job_id 的 job.json 视同不存在（整体清掉重建）
    existing = read_job(job_dir)
    if existing is not None and existing.get("job_id"):
        # job.json 可能被 builder/外部脚本裸写成枚举外状态（如剔除时代的
        # cancelled），直传会让 model_validate 抛错、整个 export 500——
        # 状态归一化统一走 store.normalize_job_status。
        existing = {**existing, "status": normalize_job_status(existing.get("status"))}
        manifest = PatchJobManifest.model_validate(existing)
        manifest.resource_name = resource_name
        manifest.resource_model_folder = model_folder
        manifest.updated_at = datetime.now(UTC).isoformat()
        write_job(job_dir, manifest.model_dump(exclude_none=False))
        return manifest

    # 全新任务：目录里可能残留没有 job.json 的旧文件，整体清掉
    if job_dir.exists():
        shutil.rmtree(job_dir)
    _ensure_dir(job_dir)

    manifest = PatchJobManifest(
        job_id=job_id,
        created_at=datetime.now(UTC).isoformat(),
        created_by="system",
        resource_type=resource.resource_type,
        resource_id=resource.id,
        resource_name=resource_name,
        resource_model_folder=model_folder,
        status="requested",
    )
    write_job(job_dir, manifest.model_dump(exclude_none=False))

    return manifest


def _load_manifest_file(job_dir: Path) -> PatchJobManifest | None:
    """从任务目录读取 job.json（状态经 ``normalize_job_status`` 归一化）。

    结构校验失败（如 resource_id 不是整数）返回 None，任务不出现在列表里。
    """
    data = read_job(job_dir)
    if data is None:
        return None
    try:
        return PatchJobManifest(**{**data, "status": normalize_job_status(data.get("status"))})
    except ValueError:
        return None


def list_patch_jobs(
    resource_type: str | None = None,
    resource_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """列出补丁任务。

    Args:
        resource_type: 按资源类型过滤。
        resource_id: 按资源 ID 过滤。
        status: 按状态过滤。
        page: 页码。
        page_size: 每页数量。

    Returns:
        分页结果。
    """
    _ensure_dir(settings.patch_jobs_dir)
    jobs: list[PatchJobManifest] = []

    for job_dir in sorted(settings.patch_jobs_dir.iterdir(), reverse=True):
        if not job_dir.is_dir():
            continue
        manifest = _load_manifest_file(job_dir)
        if manifest is None:
            continue
        if resource_type and manifest.resource_type != resource_type:
            continue
        if resource_id is not None and manifest.resource_id != resource_id:
            continue
        if status and manifest.status != status:
            continue
        jobs.append(manifest)

    total = len(jobs)
    start = (page - 1) * page_size
    end = start + page_size

    items = []
    for job in jobs[start:end]:
        dumped = job.model_dump(exclude_none=False)
        dumped["has_validation_report"] = has_validation_report(job)
        items.append(dumped)

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


def has_validation_report(manifest: PatchJobManifest) -> bool:
    """该任务是否查得到校验报告。

    查找顺序与 ``load_validation_report_by_job`` 一致：先看任务自己登记的
    报告路径，登记丢失（任务被重新创建）时再看批次报告是否仍覆盖它。

    界面据此决定要不要给出「查看校验报告」入口——试运行与从未构建的任务
    没有报告，点进去只会得到 404。
    """
    output = manifest.artifacts.output or {}
    if output.get("validation_report"):
        return True
    return find_batch_for_job(manifest.job_id) is not None


def get_patch_job(job_id: str) -> PatchJobManifest | None:
    """获取单个补丁任务。"""
    job_dir = settings.patch_jobs_dir / job_id
    return _load_manifest_file(job_dir)


def update_patch_job_status(
    job_id: str,
    status: str,
    output_artifacts: dict[str, Any] | None = None,
    summary: str | None = None,
) -> PatchJobManifest | None:
    """更新补丁任务状态。

    Args:
        job_id: 任务 ID。
        status: 新状态。
        output_artifacts: 输出产物清单。值含列表（如 sql_files），故不是 dict[str, str]。
        summary: 摘要。

    Returns:
        更新后的 manifest，若任务不存在则返回 None。
    """
    manifest = get_patch_job(job_id)
    if manifest is None:
        return None

    manifest.status = status  # type: ignore[assignment]
    if output_artifacts:
        manifest.artifacts.output = output_artifacts
    if summary:
        manifest.summary = summary
    manifest.updated_at = datetime.now(UTC).isoformat()
    if status in ("generated", "applied", "failed"):
        manifest.completed_at = datetime.now(UTC).isoformat()

    write_job(settings.patch_jobs_dir / job_id, manifest.model_dump(exclude_none=False))
    return manifest


def delete_patch_job(job_id: str) -> bool:
    """删除单个补丁任务目录。

    仅移除 `workspace/patch-jobs/{job_id}/`；资源 YAML/DBC 真相源与
    已生成的 SQL/MPQ 产物不在删除范围。

    Args:
        job_id: 任务 ID，必须符合 `{resource_type}_{id:04d}` 命名模式。

    Returns:
        任务存在并删除返回 True，任务不存在返回 False。

    Raises:
        ValueError: job_id 不符合命名模式（防路径穿越）。
    """
    if not is_job_id(job_id):
        raise ValueError(f"非法任务 ID: {job_id}")

    job_dir = settings.patch_jobs_dir / job_id
    if not job_dir.exists():
        return False

    shutil.rmtree(job_dir)
    return True
