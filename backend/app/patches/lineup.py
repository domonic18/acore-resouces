"""发布阵容推导与各层事实收集（只读）。

YAML 状态是唯一的发布门：``Resource.in_lineup = passed ∧ added ∈ {testing, official}``
（门在 ``ResourceBase`` 上，本模块接口对资源类型无关）。发布构建
（``patch build --release``）、任务保留规则（workspace_cleaner）、
``patch lineup`` / ``patch status`` 都从这里取阵容，不各自再推导一遍。
本模块不写任何文件。
"""

from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core import paths
from app.core.config import settings
from app.dbc.reader import load_dbc_record_ids
from app.models.resource_registry import types_where
from app.patches import db_applier, store
from app.patches.exporter import build_dbc_plan
from app.resources import store as resource_store
from app.resources.repository import resource_slug
from app.schemas.patch import BatchMode
from app.schemas.resource import (
    ADDED_STATUS_LABELS,
    DEBUG_STATUS_LABELS,
    DebugStatus,
    Resource,
)
from wow_dbc_tool import DBCFile

# 当前发布范围（docs/arch/06「不在范围」：宠物/NPC 发布流程现状不变）
RELEASE_RESOURCE_TYPES: tuple[str, ...] = types_where("releasable")


def load_release_resources(resource_types: Sequence[str] | None = None) -> list[Resource]:
    """读取发布范围内的全部资源 YAML（按类型名过滤，不按模型类写死）。"""
    types = tuple(resource_types) if resource_types is not None else RELEASE_RESOURCE_TYPES
    return [
        resource
        for resource_type in types
        for resource in resource_store.list_resources(resource_type)
    ]


def lineup_job_id(resource: Resource) -> str:
    """阵容 job id 与 exporter.jobs._build_job_id 同口径。"""
    return f"{resource.resource_type}_{resource.id:04d}"


def _exclusion_reason(resource: Resource) -> str:
    if resource.debug_status is DebugStatus.PASSED:
        return "调试通过但未添加（added_status=not_added）"
    debug_label = DEBUG_STATUS_LABELS[resource.debug_status]
    added_label = ADDED_STATUS_LABELS[resource.added_status]
    return f"{debug_label} / {added_label}"


@dataclass(frozen=True)
class LineupExclusion:
    """一只不在阵容的资源及其原因。"""

    job_id: str
    resource_id: int
    name: str
    stage: str
    reason: str


@dataclass(frozen=True)
class LineupSnapshot:
    """发布阵容快照：在阵容的资源与不在阵容的清单。"""

    resources: tuple[Resource, ...]
    excluded: tuple[LineupExclusion, ...]

    @property
    def job_ids(self) -> frozenset[str]:
        """阵容内全部任务 ID。"""
        return frozenset(lineup_job_id(r) for r in self.resources)


def derive_lineup(resources: Sequence[Resource] | None = None) -> LineupSnapshot:
    """按 YAML 状态推导发布阵容（资源类型无关，范围由加载处的类型列表决定）。

    Args:
        resources: 资源列表；缺省时从 `app.resources.store` 读取 ``RELEASE_RESOURCE_TYPES``。

    Returns:
        阵容快照（在阵容 / 不在阵容及原因）。
    """
    if resources is None:
        resources = load_release_resources()
    items = tuple(resources)
    included = tuple(r for r in items if r.in_lineup)
    excluded = tuple(
        LineupExclusion(
            job_id=lineup_job_id(r),
            resource_id=r.id,
            name=r.official_db.name or resource_slug(r),
            stage=r.stage,
            reason=_exclusion_reason(r),
        )
        for r in items
        if not r.in_lineup
    )
    return LineupSnapshot(resources=included, excluded=excluded)


def batch_mode(batch_dir: Path) -> BatchMode | None:
    """批次身份（``store.BatchManifest.mode``，按 staging / production 判定）。"""
    return store.load_batch_manifest(batch_dir).mode


def batch_obfuscation(batch_dir: Path) -> str | None:
    """批次 manifest 登记的混淆等级；缺失或非法值返回 None（按未混淆对待）。"""
    return store.load_batch_manifest(batch_dir).obfuscation


def _published_batches(dist_dir: Path) -> list[Path]:
    return [
        d for d in paths.batch_dirs(dist_dir) if paths.batch_has_mpq(d, paths.PUBLISHED_PATCH_GLOB)
    ]


def batch_job_ids(batch_dir: Path) -> frozenset[str]:
    """批次 manifest 声明的 job id 集合；manifest 缺失/损坏返回空集。"""
    return store.load_batch_manifest(batch_dir).job_ids


def current_dist_jobs(dist_dir: Path | None = None) -> frozenset[str]:
    """现役 dist 批次（含 patch-zhCN-*.mpq）的 job 并集——「现在补丁里有什么」。

    dist-superseded 里的归档批次不算现役。
    """
    root = dist_dir if dist_dir is not None else paths.dist_dir()
    jobs: set[str] = set()
    for batch_dir in _published_batches(root):
        jobs |= batch_job_ids(batch_dir)
    return frozenset(jobs)


def compute_lineup_shrink(
    lineup_job_ids: frozenset[str] | set[str], dist_dir: Path | None = None
) -> list[str]:
    """现役补丁里有、但 YAML 状态不在阵容的 job（发布预检的差集）。"""
    return sorted(current_dist_jobs(dist_dir) - set(lineup_job_ids))


def _batches_containing(job_id: str, root: Path) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for batch_dir in paths.batch_dirs(root):
        manifest = store.load_batch_manifest(batch_dir)
        if job_id in manifest.job_ids:
            found.append({"batch_id": batch_dir.name, "mode": manifest.mode})
    return found


def _test_db_item_state(entry: int | None) -> dict[str, Any]:
    """测试服 item_template 是否有该坐骑的物品行；数据库不可达时 imported=None。"""
    if entry is None:
        return {"imported": None, "error": "YAML 未声明 db.item_template.entry"}
    try:
        out = db_applier.run_mysql(
            f"SELECT COUNT(*) FROM `item_template` WHERE `entry` = {int(entry)};"
        )
    except db_applier.DbApplyError as exc:
        return {"imported": None, "error": str(exc)}
    return {"imported": out.strip() not in ("", "0"), "error": None}


def _head_record_ids(repo_root: Path, rel_path: Path) -> set[int] | None:
    """wow-dbc 子模块 HEAD 版本里该表的 ID 集合；git/解析失败返回 None。"""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), "show", f"HEAD:{rel_path.as_posix()}"],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0 or not result.stdout:
        return None
    # DBCFile 按文件名查 schema 注册表，临时文件必须保留原表名
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir) / rel_path.name
        tmp_path.write_bytes(result.stdout)
        try:
            dbc = DBCFile(tmp_path)
            dbc.load()
            return {int(r.get("ID")) for r in dbc.records if r.get("ID")}
        except Exception:
            return None


def _dbc_row_state(resource: Resource) -> dict[str, dict[str, Any]]:
    """四件套各表的行是否在 wow-dbc 工作区 / 子模块 HEAD。"""
    wow_dbc_dir = settings.wow_dbc_dir
    repo_root = wow_dbc_dir.parents[1] if len(wow_dbc_dir.parents) > 1 else wow_dbc_dir
    try:
        rel_path = wow_dbc_dir.relative_to(repo_root)
    except ValueError:
        rel_path = wow_dbc_dir

    state: dict[str, dict[str, Any]] = {}
    head_cache: dict[str, set[int] | None] = {}
    for plan_file in build_dbc_plan(resource).plans:
        table = plan_file.dbc_file
        record_ids = [op.record_id for op in plan_file.operations]
        if not record_ids:
            continue
        if table not in head_cache:
            head_cache[table] = _head_record_ids(repo_root, rel_path / table)
        head_ids = head_cache[table]
        worktree_ids = load_dbc_record_ids(wow_dbc_dir / table)
        state[table] = {
            "record_ids": record_ids,
            "worktree": all(rid in worktree_ids for rid in record_ids),
            "head": None if head_ids is None else all(rid in head_ids for rid in record_ids),
        }
    return state


def collect_mount_status(resource_id: int, *, resource_type: str = "mount") -> dict[str, Any]:
    """这只坐骑在哪一层：阶段、任务、批次、测试服 SQL、DBC 行。

    Raises:
        LookupError: 资源不存在。
    """
    resource = resource_store.load_resource(resource_type, resource_id)
    if resource is None:
        raise LookupError(f"未找到 {resource_type} ID={resource_id}")
    job_id = lineup_job_id(resource)
    job = store.read_job_by_id(job_id)
    return {
        "resource_id": resource.id,
        "job_id": job_id,
        "name": resource.official_db.name or resource_slug(resource),
        "debug_status": str(resource.debug_status),
        "added_status": str(resource.added_status),
        "stage": resource.stage,
        "stage_label": resource.stage_label,
        "in_lineup": resource.in_lineup,
        "job": {"status": store.normalize_job_status(job.get("status"))} if job else None,
        "staging_batches": _batches_containing(job_id, paths.mpq_dir()),
        "production_batches": _batches_containing(job_id, paths.dist_dir()),
        "in_production_batch": job_id in current_dist_jobs(),
        "test_db": _test_db_item_state(resource.db.item_template.entry),
        "dbc_rows": _dbc_row_state(resource),
    }
