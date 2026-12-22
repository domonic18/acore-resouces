"""补丁任务的运行时上下文模型、构建入口与通用 IO 助手。

JobContext 与其构建函数（build_job_context / context_from_resource）、job 发现
（find_jobs）同文件，使 mount_builder 各子模块与 audit.patch 无需导入整个
mount_builder 包；另含 YAML 读写（JSON 走 ``app.core.json_io``）、SQL 软链接、
模型目录名清理等通用助手。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from app.core.config import settings
from app.core.paths import sql_link_dir
from app.patches import exporter, store
from app.patches.build_log import log
from app.patches.errors import MountPatchBuilderError
from app.resources import store as resource_store
from app.schemas.patch import DbcPlan, SqlPlan
from app.schemas.resource import Resource

# --all-requested 模式下可处理的任务状态（已发布 applied 的不重做）。
BUILDABLE_STATUSES = ("requested", "generated", "failed")


@dataclass
class JobContext:
    """单个补丁任务的运行时上下文。

    资源与计划均在构建开始时从真相源现场读取/生成，
    任务目录中不落盘任何快照（dry-run 计划除外）。
    """

    job_dir: Path
    job_id: str
    manifest: dict[str, Any]
    resource: Resource
    dbc_plan: DbcPlan
    sql_plan: SqlPlan
    assets: dict[str, Any]


def load_yaml(path: Path) -> dict[str, Any]:
    """读取 YAML 文件。"""
    with path.open("r", encoding="utf-8") as f:
        return cast(dict[str, Any], yaml.safe_load(f) or {})


def write_yaml(path: Path, data: dict[str, Any]) -> None:
    """写入 YAML 文件（保留键序与非 ASCII 字符）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def ensure_sql_symlink() -> None:
    """确保指向 AzerothCore updates 目录的软链接存在。"""
    link_dir = sql_link_dir()
    link_dir.parent.mkdir(parents=True, exist_ok=True)
    if link_dir.exists() or link_dir.is_symlink():
        return

    real_dir = settings.acore_sql_updates_dir
    if real_dir is None:
        raise FileNotFoundError(
            "未配置 AzerothCore updates 目录。请在 .env 中设置 acore_sql_updates_dir "
            "或 ACORE_SQL_UPDATES_DIR 环境变量。"
        )
    if not real_dir.exists():
        raise FileNotFoundError(f"AzerothCore updates 目录不存在: {real_dir}")

    link_dir.symlink_to(real_dir, target_is_directory=True)
    log(f"创建软链接: {link_dir} -> {real_dir}")


def sanitize_model_folder(name: str) -> str:
    """清理模型目录名：仅保留 ASCII，去除空格、中文及其他特殊字符。

    Args:
        name: 原始模型目录名，可能包含中文或空格。

    Returns:
        清理后的全英文目录名。
    """
    ascii_only = re.sub(r"[^\x00-\x7F]", "", name)
    no_spaces = ascii_only.replace(" ", "")
    cleaned = re.sub(r"_+", "_", no_spaces.strip("_"))
    return cleaned or "model"


def build_job_context(job_dir: Path) -> JobContext:
    """从任务目录现场构建 JobContext。

    按 job.json 中的资源 ID 从 data/resources/ 读取最新 YAML，
    并现场生成 DBC/SQL 计划与资源清单。

    Raises:
        MountPatchBuilderError: job.json 缺失、损坏或资源 YAML 不存在。
    """
    job_json = job_dir / store.JOB_JSON
    try:
        manifest = store.load_job(job_dir)
    except store.PatchStoreError as exc:
        reason = "缺少" if exc.missing else "损坏"
        raise MountPatchBuilderError(f"job.json {reason}: {job_json}") from exc

    job_id = str(manifest.get("job_id") or job_dir.name)
    resource_type = manifest.get("resource_type")
    if not resource_type:
        raise MountPatchBuilderError(f"job.json 缺少 resource_type: {job_json}")
    resource_id = int(manifest.get("resource_id") or 0)

    resource = resource_store.load_resource(resource_type, resource_id)
    if resource is None:
        raise MountPatchBuilderError(
            f"{job_id} 引用的资源已不存在: {resource_type} ID={resource_id}"
        )
    if resource.resource_type != resource_type:
        raise MountPatchBuilderError(
            f"{job_id} 资源类型不匹配: 期望 {resource_type}，实际 {resource.resource_type}"
        )

    return JobContext(
        job_dir=job_dir,
        job_id=job_id,
        manifest=manifest,
        resource=resource,
        dbc_plan=exporter.build_dbc_plan(resource),
        sql_plan=exporter.build_sql_plan(resource),
        assets=exporter.build_assets_json(resource),
    )


def context_from_resource(resource: Resource, job_dir: Path) -> JobContext:
    """直接以资源为输入现场构建 JobContext，不要求任务目录已有 job.json。

    发布构建（``--release``）的输入是 YAML 阵容而非任务列表：任务目录只是
    产物的登记处。dry-run 不建任务，缺 job.json 时合成最小 manifest；
    已有 job.json 则沿用它（保留状态与产物登记，供报告/状态回写沿用）。

    Raises:
        MountPatchBuilderError: job.json 损坏。
    """
    manifest: dict[str, Any] = {"job_id": job_dir.name, "status": "requested"}
    try:
        manifest.update(store.load_job(job_dir))
    except store.PatchStoreError as exc:
        if not exc.missing:
            raise MountPatchBuilderError(f"job.json 损坏: {exc.path}") from exc
    manifest.setdefault("job_id", job_dir.name)

    return JobContext(
        job_dir=job_dir,
        job_id=str(manifest["job_id"]),
        manifest=manifest,
        resource=resource,
        dbc_plan=exporter.build_dbc_plan(resource),
        sql_plan=exporter.build_sql_plan(resource),
        assets=exporter.build_assets_json(resource),
    )


def find_jobs(
    patch_jobs_dir: Path,
    all_requested: bool,
    job_ids: list[str] | None,
) -> tuple[list[JobContext], set[str]]:
    """查找要处理的任务，并现场构建各任务的 JobContext。

    Args:
        patch_jobs_dir: 补丁任务根目录。
        all_requested: 是否处理所有可处理状态的任务。
        job_ids: 指定的任务 ID 列表。

    Returns:
        (任务上下文列表, 需要重建的任务 ID 集合)

    Raises:
        MountPatchBuilderError: 未指定任务且未使用 --all-requested，或没有可处理的任务。
    """
    dirs = _select_job_dirs(patch_jobs_dir, all_requested, job_ids)

    contexts: list[JobContext] = []
    rebuild: set[str] = set()
    for d in dirs:
        data = store.read_job(d)
        if data is None:
            if (d / store.JOB_JSON).exists():
                log(f"  警告：跳过任务 {d.name}: job.json 损坏")
            continue
        status = data.get("status")
        # 显式指定任务时不过滤状态——用户点名要构建哪个任务就是覆盖意图，
        # 已发布（applied）的任务也允许重建。all_requested 模式才排除 applied，
        # 否则每次「构建全部」都会把已发布的批次重做一遍。
        if not _is_buildable(status, explicit=bool(job_ids)):
            continue
        if status == "generated":
            rebuild.add(d.name)
        try:
            contexts.append(build_job_context(d))
        except MountPatchBuilderError as exc:
            log(f"  警告：跳过任务 {d.name}: {exc}")

    if not contexts:
        raise MountPatchBuilderError(
            "没有可处理的任务。",
            job_ids=list(job_ids) if job_ids else [],
        )
    return contexts, rebuild


def _select_job_dirs(
    patch_jobs_dir: Path,
    all_requested: bool,
    job_ids: list[str] | None,
) -> list[Path]:
    """按 --jobs / --all-requested 解析待处理的任务目录列表。"""
    if job_ids:
        return [patch_jobs_dir / jid for jid in job_ids]
    if not all_requested:
        raise MountPatchBuilderError("请指定 --jobs 或 --all-requested")
    if not patch_jobs_dir.exists():
        raise MountPatchBuilderError(f"补丁任务目录不存在: {patch_jobs_dir}")
    return sorted(patch_jobs_dir.iterdir())


def _is_buildable(status: object, explicit: bool) -> bool:
    """显式点名的任务不看状态；--all-requested 只处理未发布（非 applied）的任务。"""
    return explicit or status in BUILDABLE_STATUSES
