"""发布构建收尾：DBC 非阵容行修剪与模块目录清理。

两项都是破坏性操作，统一走「compute_* 只算计划 → --dry-run 可见 → apply_* 才动文件」。
发布区（wow-dbc 工作区 / 模块 mounts/）= 阵容的纯函数：跑完 ``--release`` 后，
``git status`` 的差异就是本次发布的内容差异。
"""

from __future__ import annotations

import re
import shutil
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.paths import wow_dbc_dir as default_wow_dbc_dir
from app.dbc.reader import load_dbc_record_ids
from app.dbc.registry import PRUNE_MIN_IDS
from app.patches.client_state import ClientState, dbc_ids, get_client_state
from app.patches.context import sanitize_model_folder
from app.patches.dbc_merge import sort_records_by_id
from app.patches.errors import MountPatchBuilderError
from app.patches.exporter import build_dbc_plan
from app.resources.repository import resource_slug
from app.schemas.resource import Resource
from wow_dbc_tool import DBCFile

_MODULE_DIR_RE = re.compile(r"^(\d{4})_(.+)$")
_INIT_MARKER = ".release-split-initialized"
_BACKUP_PREFIX = "mcc-release-split-"


# ---------------------------------------------------------------------------
# DBC 修剪
# ---------------------------------------------------------------------------


@dataclass
class TablePrunePlan:
    dbc_file: str
    # 将从源表删除的行（候选 ∩ 源表现存）
    delete_ids: list[int] = field(default_factory=list)
    # 候选但源表里没有（从未构建过的 pending 候选），无需操作
    missing_ids: list[int] = field(default_factory=list)
    # 候选但落在官方段（YAML 声明了官方 ID）——只报告，永不删除
    protected_ids: list[int] = field(default_factory=list)
    # 候选但属发行方基线（patch-5）的行——不删、不入作用域，只报告
    publisher_ids: list[int] = field(default_factory=list)


@dataclass
class PrunePlan:
    tables: dict[str, TablePrunePlan] = field(default_factory=dict)

    @property
    def retired_auto(self) -> dict[str, list[int]]:
        """自动退役作用域（写入批次 manifest）：非阵容 YAML 声明的全部自定义 ID。

        含源表本就没有的行：它们可能还在档案链（上一版发布包 / 快照）里，发布前
        重跑 ``--release`` 时若不进作用域，合并会把刚退役的行并回新包。
        """
        return {
            name: sorted(table.delete_ids + table.missing_ids)
            for name, table in self.tables.items()
            if table.delete_ids or table.missing_ids
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            name: {
                "delete_ids": list(table.delete_ids),
                "missing_ids": list(table.missing_ids),
                "protected_ids": list(table.protected_ids),
                "publisher_ids": list(table.publisher_ids),
            }
            for name, table in self.tables.items()
        }


def publisher_table_ids(
    tables: Iterable[str], state: ClientState | None = None
) -> dict[str, set[int]]:
    """发行方档案（patch-5 基线）里这些表的行 ID。

    非阵容 YAML 声明的 ID 若落在发行方基线里，不得进自动退役作用域：按作用域
    合并会把它从补丁里剔掉（玩家删掉 patch-5 后内容就少了），行保全守卫又因
    作用域豁免而不报——与名单「发行方行禁止入名单」是同一条规则。

    Args:
        tables: 逻辑表名（如 ``Item.dbc``）。
        state: 客户端状态视图；缺省取进程级单例。

    Returns:
        表名 → 发行方档案里该表的 ID 集合（无副本的表不出现）。
    """
    state = state if state is not None else get_client_state()
    result: dict[str, set[int]] = {}
    for table in tables:
        ids: set[int] = set()
        for copy in state.resolve_dbc_copies(table, scope="publisher"):
            ids |= dbc_ids(state.extract_table(copy, name=table).read_bytes())
        if ids:
            result[table] = ids
    return result


def _plan_ids_by_table(resources: list[Resource]) -> dict[str, set[int]]:
    """各可修剪表被这批资源的 DBC 计划声明的 ID。"""
    ids: dict[str, set[int]] = {}
    for resource in resources:
        for plan_file in build_dbc_plan(resource).plans:
            if plan_file.dbc_file in PRUNE_MIN_IDS:
                bucket = ids.setdefault(plan_file.dbc_file, set())
                bucket.update(int(op.record_id) for op in plan_file.operations)
    return ids


def compute_prune_plan(
    lineup: list[Resource],
    non_lineup: list[Resource],
    wow_dbc_dir: Path | None = None,
    *,
    publisher: Mapping[str, set[int]] | None = None,
) -> PrunePlan:
    """待删行(表) = 非阵容 YAML 声明的 id − 阵容 YAML 声明的 id − 官方段 − 发行方基线行。"""
    wow_dbc_dir = Path(wow_dbc_dir or default_wow_dbc_dir())
    protected_by_table = _plan_ids_by_table(lineup)
    candidates = _plan_ids_by_table(non_lineup)
    plan = PrunePlan()
    for dbc_file, floor in PRUNE_MIN_IDS.items():
        if dbc_file not in candidates:
            continue
        below = sorted(i for i in candidates[dbc_file] if i < floor)
        publisher_rows = publisher.get(dbc_file, set()) if publisher else set()
        to_delete = sorted(
            i
            for i in candidates[dbc_file]
            if i >= floor and i not in protected_by_table.get(dbc_file, set())
        )
        existing = load_dbc_record_ids(wow_dbc_dir / dbc_file)
        plan.tables[dbc_file] = TablePrunePlan(
            dbc_file=dbc_file,
            delete_ids=[i for i in to_delete if i in existing and i not in publisher_rows],
            missing_ids=[i for i in to_delete if i not in existing and i not in publisher_rows],
            protected_ids=below,
            publisher_ids=[i for i in to_delete if i in publisher_rows],
        )
    return plan


def apply_prune(
    plan: PrunePlan,
    *,
    dry_run: bool = False,
    wow_dbc_dir: Path | None = None,
) -> dict[str, int]:
    """从 wow-dbc 工作区删除计划行，写出前按 ID 升序。

    Returns:
        {表: 删除行数}；dry_run 时为预期行数。
    """
    wow_dbc_dir = Path(wow_dbc_dir or default_wow_dbc_dir())
    deleted: dict[str, int] = {}
    for name, table in plan.tables.items():
        if not table.delete_ids:
            continue
        if dry_run:
            deleted[name] = len(table.delete_ids)
            continue
        path = wow_dbc_dir / name
        dbc = DBCFile(path)
        dbc.load()
        count = sum(dbc.delete(ID=record_id) for record_id in table.delete_ids)
        if count != len(table.delete_ids):
            raise MountPatchBuilderError(
                f"DBC 修剪 {name}：计划删除 {len(table.delete_ids)} 行，实际删除 {count} 行"
                "（源表在计划后发生变化），已中止，未写出文件。"
            )
        sort_records_by_id(dbc)
        dbc.save(path)
        deleted[name] = count
    return deleted


# ---------------------------------------------------------------------------
# 模块目录清理
# ---------------------------------------------------------------------------


@dataclass
class ModuleCleanupPlan:
    mounts_dir: Path
    backups_root: Path
    # 目录名 → 原因：no_yaml / not_in_lineup / stale_slug
    delete_dirs: dict[str, str] = field(default_factory=dict)
    keep_dirs: list[str] = field(default_factory=list)
    backup_dir: Path | None = None
    first_run: bool = False

    def to_dict(self) -> dict[str, Any]:
        reasons: dict[str, list[str]] = {}
        for name, reason in sorted(self.delete_dirs.items()):
            reasons.setdefault(reason, []).append(name)
        return {
            "mounts_dir": str(self.mounts_dir),
            "delete": reasons,
            "delete_count": len(self.delete_dirs),
            "keep": sorted(self.keep_dirs),
            "keep_count": len(self.keep_dirs),
            "first_run": self.first_run,
            "backup_dir": str(self.backup_dir) if self.backup_dir else None,
        }


def default_backups_root() -> Path:
    return settings.acore_deploy_dir / "data" / "backups"


def plan_module_cleanup(
    mounts_dir: Path,
    lineup: list[Resource],
    all_resources: list[Resource],
    *,
    backups_root: Path | None = None,
) -> ModuleCleanupPlan:
    r"""模块 mounts/ 目录集合 == 坐骑阵容的目录集合。

    只看坐骑：变装 SQL 落 ``updates/costumes/``，ID 空间与 mounts/ 独立。
    目录名 ``^(\\d{4})_``：id 0（调试分流等非资源目录）保留；无对应 YAML → 删；
    非阵容 → 删；阵容但 slug 与当前 model_folder 不一致 → 删（旧目录里的同名
    SQL 文件会让 AC 更新器按 basename 重复应用，甚至 FATAL）。首跑移到备份目录
    而非直接删，之后直接删。
    """
    mounts_dir = Path(mounts_dir)
    lineup = [resource for resource in lineup if resource.resource_type == "mount"]
    all_resources = [resource for resource in all_resources if resource.resource_type == "mount"]
    root = Path(backups_root) if backups_root is not None else default_backups_root()
    first_run = not (root / _INIT_MARKER).is_file()
    plan = ModuleCleanupPlan(
        mounts_dir=mounts_dir,
        backups_root=root,
        first_run=first_run,
        backup_dir=root / f"{_BACKUP_PREFIX}{datetime.now():%Y%m%d}" if first_run else None,
    )
    lineup_dirs = {f"{r.id:04d}_{sanitize_model_folder(resource_slug(r))}" for r in lineup}
    lineup_ids = {r.id for r in lineup}
    known_ids = {r.id for r in all_resources}
    if not mounts_dir.is_dir():
        return plan
    for entry in sorted(mounts_dir.iterdir()):
        if not entry.is_dir():
            continue
        match = _MODULE_DIR_RE.match(entry.name)
        if match is None or int(match.group(1)) == 0:
            plan.keep_dirs.append(entry.name)
            continue
        resource_id = int(match.group(1))
        if entry.name in lineup_dirs:
            plan.keep_dirs.append(entry.name)
        elif resource_id in lineup_ids:
            plan.delete_dirs[entry.name] = "stale_slug"
        elif resource_id in known_ids:
            plan.delete_dirs[entry.name] = "not_in_lineup"
        else:
            plan.delete_dirs[entry.name] = "no_yaml"
    return plan


def apply_module_cleanup(plan: ModuleCleanupPlan, *, dry_run: bool = False) -> dict[str, Any]:
    """执行模块目录清理：首跑 move 到备份并写标记，之后 rmtree。

    Returns:
        ``{"moved": [...], "backup_dir": ...}`` / ``{"removed": [...]}``；
        dry_run 时键为 ``would_move`` / ``would_remove``。
    """
    names = sorted(plan.delete_dirs)
    action = "move" if plan.first_run else "remove"
    if dry_run:
        return {f"would_{action}": names}
    if not names:
        return {f"{action}d" if action == "move" else "removed": []}
    if plan.first_run:
        assert plan.backup_dir is not None
        plan.backup_dir.mkdir(parents=True, exist_ok=True)
        for name in names:
            shutil.move(str(plan.mounts_dir / name), str(plan.backup_dir / name))
        plan.backups_root.mkdir(parents=True, exist_ok=True)
        (plan.backups_root / _INIT_MARKER).write_text(
            f"首次 --release 模块目录分流已完成：{datetime.now().isoformat(timespec='seconds')}\n",
            encoding="utf-8",
        )
        return {"moved": names, "backup_dir": str(plan.backup_dir)}
    for name in names:
        shutil.rmtree(plan.mounts_dir / name)
    return {"removed": names}
