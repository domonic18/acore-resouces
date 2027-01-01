"""MPQ 打包与批次 manifest / readme 输出。

将 DBC 必需集、图标基础设施与各任务客户端资源复制到 staging 目录，
调用 tools/wow-mpq-cli 打包为批次 MPQ，并持久化 manifest.json 与 readme.txt。
补丁在 patch-5 全量内容基线上打包（_baseline.py）：基线文件先铺满 staging，
管线文件按同路径覆盖，产物单补丁自足。各任务资产闭包的复制与完整性校验在
``_mpq_assets``。
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core import paths
from app.core.json_io import save_json
from app.core.paths import wow_dbc_dir
from app.dbc.constants import DBC_ARCHIVE_DIR
from app.dbc.registry import REQUIRED_DBC_FILES, VEHICLE, VEHICLE_DBC_FAMILY
from app.patches.build_log import log
from app.patches.client_state import ClientState, get_client_state
from app.patches.context import JobContext
from app.patches.dbc_merge import DbcMergeError, RetiredRows, merge_client_table
from app.patches.errors import MountPatchBuilderError
from app.patches.exporter import SUPPORTED_PATCH_RESOURCE_TYPES
from app.patches.icon_infra import stage_icon_infrastructure
from app.patches.mpq_obfuscator import MpqObfuscationError, obfuscate_mpq_file
from app.resources.store import list_resources
from app.schemas.patch import BatchMode
from app.schemas.resource import Resource

from ._baseline import stage_patch5_baseline
from ._mpq_assets import closure_summary_entry, copy_assets_to_staging, verify_closure


@dataclass(frozen=True)
class MpqBuildRequest:
    """一次批次打包的输入与选项。

    Attributes:
        contexts: 要处理的任务上下文列表。
        sql_files: 已生成的 SQL 文件路径列表（可能为空，表示所有资源 SQL 均已存在）。
        mode: 批次身份——staging（调试构建）/ production（``--release``，唯一可
            publish 的来源）；写入 manifest，无 mode 的历史批次按 staging 对待。
        obfuscation: 混淆等级，"basic" 时打包后剥除档案内 (listfile)/(attributes)。
        resources: 全量资源（mount + pet），用于确定图标基础设施要携带的贴图；
            缺省时从资源仓库加载全部受支持类型。
        client_state: 客户端状态视图；缺省取进程级单例。用于把客户端生效的
            DBC 行并入我们发布的表（补丁不能让客户端内容变少），以及跳过
            客户端已有的图标。
        manifest_extra: 追加进 manifest 的字段（发布构建用它记录阵容收缩等）。
        retired_auto: ``--release`` 修剪掉的非阵容行 {表名: ID}；合并时按退役处理
            （不并回），调用方同时把它写进 manifest 供 publish 行保全校验。
    """

    contexts: list[JobContext]
    sql_files: list[Path]
    mode: BatchMode = "staging"
    obfuscation: str = "none"
    resources: Sequence[Resource] | None = None
    client_state: ClientState | None = None
    manifest_extra: Mapping[str, Any] | None = None
    retired_auto: Mapping[str, Sequence[int]] | None = None


def _manifest_kind(rel: Path) -> str:
    """按归档内路径判定清单条目类型。"""
    parts = rel.parts
    if parts[:1] == (DBC_ARCHIVE_DIR,):
        return "dbc"
    if parts[:2] == ("Interface", "icons"):
        return "icon"
    return "asset"


def _manifest_files(staging: Path) -> list[dict[str, Any]]:
    """枚举 staging 文件生成清单条目（相对路径 + 体积 + sha256）。

    须在 staging 被 rmtree 前调用；清单本身不打入 MPQ 归档。
    """
    entries: list[dict[str, Any]] = []
    for f in sorted(staging.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(staging)
        data = f.read_bytes()
        entries.append(
            {
                "path": rel.as_posix(),
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "kind": _manifest_kind(rel),
            }
        )
    return entries


def _base_manifest(request: MpqBuildRequest, timestamp: str) -> dict[str, Any]:
    """批次 manifest 骨架（dry-run 也返回它，供 ``--json`` 预览）。"""
    manifest: dict[str, Any] = {
        "batch": timestamp,
        "mpq": paths.MPQ_FILENAME,
        "mode": request.mode,
        "obfuscation": request.obfuscation,
        "generated_at": datetime.now(UTC).isoformat(),
        "jobs": [ctx.job_id for ctx in request.contexts],
        "files": [],
    }
    manifest.update(request.manifest_extra or {})
    return manifest


def _dbc_file_list(contexts: Sequence[JobContext]) -> list[str]:
    """本次要打包的 DBC 表：必需集，加上有载具坐骑 / 载具计划时的四张载具表。

    Vehicle.dbc 不属必需集：仅当批次内存在载具坐骑（或自建载具记录的计划）时
    才打包，避免每个 MPQ 无条件携带 412 条官方载具记录。复用官方 312/315 的
    载具坐骑不生成 Vehicle.dbc 计划，但仍需整套发送：客户端的 Vehicle.dbc 来自
    历史补丁（内容是现代提取版，312 行引用 BFA 座位 2764/2765），而 VehicleSeat
    等表若仍用客户端官方版就找不到这些行 → 挂件上车即除零崩溃（2026-11-24
    雷龙事故）。四张载具表必须同源配套。
    """
    dbc_files = list(REQUIRED_DBC_FILES)
    plan_dbc_names = {plan_file.dbc_file for ctx in contexts for plan_file in ctx.dbc_plan.plans}
    any_vehicle = any(getattr(ctx.resource, "vehicle", None) is not None for ctx in contexts)
    if VEHICLE.name in plan_dbc_names or any_vehicle:
        for family in VEHICLE_DBC_FAMILY:
            if family not in dbc_files:
                dbc_files.append(family)
    return dbc_files


def _merge_dbc_tables(
    request: MpqBuildRequest, staging: Path, state: ClientState
) -> list[dict[str, Any]]:
    """把每张表与客户端生效行合并后写入 staging/DBFilesClient，返回各表合并结果。

    MPQ 的 DBC 是整文件覆盖：我们发布的表必须是客户端生效表的超集，
    否则补丁会把客户端已有的行删掉（2026-11-29 远征补给包图标消失即此因）。

    Raises:
        MountPatchBuilderError: 任一表合并失败。
    """
    dbc_staging = staging / DBC_ARCHIVE_DIR
    dbc_staging.mkdir(parents=True, exist_ok=True)
    retired = RetiredRows.load(auto=request.retired_auto)
    results: list[dict[str, Any]] = []
    for dbc_name in _dbc_file_list(request.contexts):
        src = wow_dbc_dir() / dbc_name
        if not src.exists():
            continue
        try:
            merged = merge_client_table(
                dbc_name, src, dbc_staging / dbc_name, state, retired=retired
            )
        except DbcMergeError as exc:
            raise MountPatchBuilderError(f"DBC 合并失败：{exc}") from exc
        results.append(merged.to_dict())
    return results


def _client_state_section(state: ClientState, tables: list[dict[str, Any]]) -> dict[str, Any]:
    """manifest.client_state：客户端档案链快照 + 各表合并结果。"""
    return {
        "available": state.available,
        "publisher_archives": [
            {"label": a.label, "role": a.role.value, "path": str(a.path)}
            for a in state.publisher_archives()
        ],
        "baseline": [
            {"label": a.label, "patch_number": a.priority, "path": str(a.path)}
            for a in state.published_archives()
        ],
        "tables": tables,
    }


def _load_all_resources() -> list[Resource]:
    """缺省资源集：全部受支持类型的全量资源（图标基础设施据此决定携带哪些贴图）。"""
    return [
        resource
        for resource_type in SUPPORTED_PATCH_RESOURCE_TYPES
        for resource in list_resources(resource_type)
    ]


def _create_mpq(staging: Path, mpq_path: Path) -> None:
    """调 mpqcli 把 staging 打成批次 MPQ，随后删除 staging。

    mpqcli 的逐文件进度走 stderr：子进程直接写 fd，redirect_stdout 管不到它，
    落到 stdout 会污染 `--json` 的机读输出。
    """
    subprocess.run(
        [
            str(paths.mpqcli_path()),
            "create",
            str(staging),
            "--output",
            str(mpq_path),
            "--game",
            "wow-wotlk",
        ],
        check=True,
        stdout=sys.stderr,
    )
    shutil.rmtree(staging, ignore_errors=True)


def _obfuscate(mpq_path: Path, job_ids: list[str]) -> None:
    """Basic 混淆：剥除档案内 (listfile)/(attributes)。

    Raises:
        MountPatchBuilderError: 混淆失败。
    """
    log("混淆 MPQ（剥除 (listfile)/(attributes)）...")
    try:
        obfuscate_mpq_file(mpq_path)
    except MpqObfuscationError as exc:
        raise MountPatchBuilderError(f"MPQ 混淆失败：{exc}", job_ids=job_ids) from exc


def _write_readme(mpq_dir: Path, request: MpqBuildRequest) -> None:
    """批次 readme.txt（人读的批次说明）。"""
    mount_names = ", ".join(ctx.resource.official_db.name or ctx.job_id for ctx in request.contexts)
    sql_section = "\n".join(f"SQL: {f}" for f in request.sql_files) or "SQL: (无新增)"
    readme = mpq_dir / "readme.txt"
    readme.write_text(
        f"Patch: {paths.MPQ_FILENAME}\n"
        f"Generated: {datetime.now(UTC).isoformat()}\n"
        f"Mode: {request.mode}\n"
        f"Baseline: 旧 patch-zhCN-5 全量内容包（本补丁已含其全部内容，发布时同名覆盖）\n"
        f"{sql_section}\n"
        f"Jobs: {', '.join(ctx.job_id for ctx in request.contexts)}\n"
        f"Mounts: {mount_names}\n",
        encoding="utf-8",
    )


def build_mpq(
    request: MpqBuildRequest, *, dry_run: bool = False
) -> tuple[Path, dict[str, list[Path]], dict[str, Any]]:
    """构建批次 MPQ 并持久化 manifest.json。

    Args:
        request: 打包输入与选项（见 ``MpqBuildRequest``）。
        dry_run: 为 True 时只返回路径，不创建文件。

    Returns:
        (mpq_path, {job_id: [相对路径列表]}, 批次清单 dict)
    """
    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    mpq_dir = paths.mpq_dir() / timestamp
    mpq_path = mpq_dir / paths.MPQ_FILENAME
    manifest = _base_manifest(request, timestamp)
    if dry_run:
        return mpq_path, {}, manifest

    mpq_dir.mkdir(parents=True, exist_ok=True)
    staging = mpq_dir / "staging"
    state = request.client_state if request.client_state is not None else get_client_state()
    # 补丁在 patch-5 全量内容基线上打包：基线文件先铺满 staging，管线文件
    # （DBC 合并结果 / 图标 / 资产闭包）按同路径覆盖。产物以同名 5 号覆盖
    # 玩家手动安装的旧 5 号，单包自足，1 年的 MCC 历史内容不丢。
    manifest["patch5_baseline"] = stage_patch5_baseline(staging)
    tables = _merge_dbc_tables(request, staging, state)
    manifest["client_state"] = _client_state_section(state, tables)

    resources = request.resources if request.resources is not None else _load_all_resources()
    icon_infra = stage_icon_infrastructure(staging, resources, client_state=state)
    if icon_infra["missing"]:
        manifest["missing_icons"] = icon_infra["missing"]
    # 图标基础设施表（SpellIcon/ItemDisplayInfo）同样并入了客户端的行
    manifest["client_state"]["tables"].extend(icon_infra.get("dbc_merged", []))
    skipped_icons: list[dict[str, Any]] = list(icon_infra.get("skipped", []))

    job_assets: dict[str, list[Path]] = {}
    closure_summary: list[dict[str, Any]] = []
    for ctx in request.contexts:
        written, skipped = copy_assets_to_staging(ctx.assets, staging, client_state=state)
        job_assets[ctx.job_id] = written
        skipped_icons.extend(skipped)
        closure_summary.append(closure_summary_entry(ctx))
    verify_closure(request.contexts, job_assets)
    manifest["closure"] = closure_summary
    if skipped_icons:
        manifest["skipped_existing_icons"] = skipped_icons
    manifest["files"] = _manifest_files(staging)

    _create_mpq(staging, mpq_path)
    if request.obfuscation == "basic":
        _obfuscate(mpq_path, [ctx.job_id for ctx in request.contexts])
    save_json(mpq_dir / "manifest.json", manifest)
    _write_readme(mpq_dir, request)
    return mpq_path, job_assets, manifest
