"""发布阵容推导与各层事实收集（只读）。

YAML 状态是唯一的发布门：``Mount.in_lineup = passed ∧ added ∈ {testing, official}``。
发布构建（``patch build --release``）、任务保留规则（workspace_cleaner）、
``patch lineup`` / ``patch status`` 都从这里取阵容，不各自再推导一遍。
本模块不写任何文件。
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.schemas.patch import BatchMode
from app.schemas.resource import (
    ADDED_STATUS_LABELS,
    DEBUG_STATUS_LABELS,
    DebugStatus,
    Mount,
)

LINEUP_RESOURCE_TYPE = "mount"

_DIST_PATCH_GLOB = "patch-zhCN-*.mpq"


def lineup_job_id(resource: Mount) -> str:
    """阵容 job id 与 patch_exporter._build_job_id 同口径。"""
    return f"{resource.resource_type}_{resource.id:04d}"


def _exclusion_reason(mount: Mount) -> str:
    if mount.debug_status is DebugStatus.PASSED:
        return "调试通过但未添加（added_status=not_added）"
    return f"{DEBUG_STATUS_LABELS[mount.debug_status]} / {ADDED_STATUS_LABELS[mount.added_status]}"


@dataclass(frozen=True)
class LineupExclusion:
    job_id: str
    resource_id: int
    name: str
    stage: str
    reason: str


@dataclass(frozen=True)
class LineupSnapshot:
    resources: tuple[Mount, ...]
    excluded: tuple[LineupExclusion, ...]

    @property
    def job_ids(self) -> frozenset[str]:
        return frozenset(lineup_job_id(r) for r in self.resources)


def derive_lineup(mounts: list[Mount] | None = None) -> LineupSnapshot:
    """按 YAML 状态推导发布阵容（仅 mount）。

    Args:
        mounts: 资源列表；缺省时从 resource_store 读取全部坐骑。

    Returns:
        阵容快照（在阵容 / 不在阵容及原因）。
    """
    if mounts is None:
        from app.services.resource_store import list_resources

        resources = list_resources(LINEUP_RESOURCE_TYPE)
        mounts = [r for r in resources if isinstance(r, Mount)]
    included = tuple(r for r in mounts if r.in_lineup)
    excluded = tuple(
        LineupExclusion(
            job_id=lineup_job_id(r),
            resource_id=r.id,
            name=r.official_db.name or r.model_folder,
            stage=r.stage,
            reason=_exclusion_reason(r),
        )
        for r in mounts
        if not r.in_lineup
    )
    return LineupSnapshot(resources=included, excluded=excluded)


def load_batch_manifest(batch_dir: Path) -> dict[str, Any]:
    """读批次 manifest.json；不存在或损坏时返回空 dict。"""
    manifest_path = batch_dir / "manifest.json"
    if not manifest_path.is_file():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def batch_mode(batch_dir: Path) -> BatchMode | None:
    """批次身份；分层上线前的历史批次无 mode，返回 None（按 staging 对待）。"""
    mode = load_batch_manifest(batch_dir).get("mode")
    return mode if mode in ("staging", "production") else None


def batch_obfuscation(batch_dir: Path) -> str | None:
    """批次 manifest 登记的混淆等级；缺失或非法值返回 None（按未混淆对待）。"""
    level = load_batch_manifest(batch_dir).get("obfuscation")
    return level if level in ("none", "basic") else None


def _manifest_job_ids(manifest: dict[str, Any]) -> set[str]:
    jobs: set[str] = set()
    for job in manifest.get("jobs") or []:
        if isinstance(job, str):
            jobs.add(job)
        elif isinstance(job, dict) and job.get("job_id"):
            jobs.add(str(job["job_id"]))
    return jobs


def _published_batches(dist_dir: Path) -> list[Path]:
    if not dist_dir.is_dir():
        return []
    return [d for d in sorted(dist_dir.iterdir()) if d.is_dir() and any(d.glob(_DIST_PATCH_GLOB))]


def batch_job_ids(batch_dir: Path) -> set[str]:
    """批次 manifest 声明的 job id 集合；manifest 缺失/损坏返回空集。"""
    return _manifest_job_ids(load_batch_manifest(batch_dir))


def current_dist_jobs(dist_dir: Path | None = None) -> frozenset[str]:
    """现役 dist 批次（含 patch-zhCN-*.mpq）的 job 并集——「现在补丁里有什么」。

    dist-superseded 里的归档批次不算现役。
    """
    from app.services import patch_publisher

    root = dist_dir if dist_dir is not None else patch_publisher.DIST_DIR
    jobs: set[str] = set()
    for batch_dir in _published_batches(root):
        jobs |= _manifest_job_ids(load_batch_manifest(batch_dir))
    return frozenset(jobs)


def compute_lineup_shrink(
    lineup_job_ids: frozenset[str] | set[str], dist_dir: Path | None = None
) -> list[str]:
    """现役补丁里有、但 YAML 状态不在阵容的 job（发布预检的差集）。"""
    return sorted(current_dist_jobs(dist_dir) - set(lineup_job_ids))


def _batches_containing(job_id: str, root: Path) -> list[dict[str, Any]]:
    if not root.is_dir():
        return []
    found: list[dict[str, Any]] = []
    for batch_dir in sorted(root.iterdir()):
        if not batch_dir.is_dir():
            continue
        manifest = load_batch_manifest(batch_dir)
        if job_id in _manifest_job_ids(manifest):
            found.append(
                {
                    "batch_id": batch_dir.name,
                    "mode": batch_mode(batch_dir),
                }
            )
    return found


def _load_job(job_id: str) -> dict[str, Any] | None:
    job_path = settings.patch_jobs_dir / job_id / "job.json"
    if not job_path.is_file():
        return None
    try:
        data = json.loads(job_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _test_db_item_state(entry: int | None) -> dict[str, Any]:
    """测试服 item_template 是否有该坐骑的物品行；数据库不可达时 imported=None。"""
    if entry is None:
        return {"imported": None, "error": "YAML 未声明 db.item_template.entry"}
    from app.services import patch_db_applier

    try:
        out = patch_db_applier.run_mysql(
            f"SELECT COUNT(*) FROM `item_template` WHERE `entry` = {int(entry)};"
        )
    except patch_db_applier.DbApplyError as exc:
        return {"imported": None, "error": str(exc)}
    return {"imported": out.strip() not in ("", "0"), "error": None}


def _head_record_ids(repo_root: Path, rel_path: Path) -> set[int] | None:
    """wow-dbc 子模块 HEAD 版本里该表的 ID 集合；git/解析失败返回 None。"""
    from wow_dbc_tool import DBCFile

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


def _dbc_row_state(mount: Mount) -> dict[str, dict[str, Any]]:
    """四件套各表的行是否在 wow-dbc 工作区 / 子模块 HEAD。"""
    from app.services import mount_patch_builder as mpb
    from app.services.mount_patch_builder._dbc import load_dbc_record_ids
    from app.services.patch_exporter import build_dbc_plan

    wow_dbc_dir = Path(mpb.WOW_DBC_DIR)
    repo_root = wow_dbc_dir.parents[1] if len(wow_dbc_dir.parents) > 1 else wow_dbc_dir
    try:
        rel_path = wow_dbc_dir.relative_to(repo_root)
    except ValueError:
        rel_path = wow_dbc_dir

    state: dict[str, dict[str, Any]] = {}
    head_cache: dict[str, set[int] | None] = {}
    for plan_file in build_dbc_plan(mount).plans:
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


def collect_mount_status(resource_id: int) -> dict[str, Any]:
    """这只坐骑在哪一层：阶段、任务、批次、测试服 SQL、DBC 行。

    Raises:
        LookupError: 坐骑不存在。
    """
    from app.services import patch_publisher
    from app.services.resource_store import load_resource

    resource = load_resource(LINEUP_RESOURCE_TYPE, resource_id)
    if not isinstance(resource, Mount):
        raise LookupError(f"未找到 mount ID={resource_id}")
    job_id = lineup_job_id(resource)
    job = _load_job(job_id)
    return {
        "resource_id": resource.id,
        "job_id": job_id,
        "name": resource.official_db.name or resource.model_folder,
        "debug_status": str(resource.debug_status),
        "added_status": str(resource.added_status),
        "stage": resource.stage,
        "stage_label": resource.stage_label,
        "in_lineup": resource.in_lineup,
        "job": {"status": job.get("status")} if job else None,
        "staging_batches": _batches_containing(job_id, Path(settings.mpq_output_dir)),
        "production_batches": _batches_containing(job_id, patch_publisher.DIST_DIR),
        "in_production_batch": job_id in current_dist_jobs(),
        "test_db": _test_db_item_state(resource.db.item_template.entry),
        "dbc_rows": _dbc_row_state(resource),
    }
