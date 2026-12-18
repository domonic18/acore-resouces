"""MPQ 打包与批次 manifest / readme 输出。

将 DBC 必需集、图标基础设施与各任务客户端资源复制到 staging 目录，
调用 tools/wow-mpq-cli 打包为批次 MPQ，并持久化 manifest.json 与 readme.txt。
补丁在 patch-5 全量内容基线上打包（_baseline.py）：基线文件先铺满 staging，
管线文件按同路径覆盖，产物单补丁自足。
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.json_io import save_json
from app.schemas.patch import BatchMode
from app.schemas.resource import Resource
from app.services import patch_paths
from app.services.client_state import ClientState, get_client_state
from app.services.dbc_merge import DbcMergeError, RetiredRows, merge_client_table
from app.services.dbc_registry import REQUIRED_DBC_FILES, VEHICLE, VEHICLE_DBC_FAMILY
from app.services.icon_infrastructure import stage_icon_infrastructure
from app.services.mpq_obfuscator import MpqObfuscationError, obfuscate_mpq_file
from app.services.patch_context import JobContext
from app.services.patch_errors import MountPatchBuilderError
from app.services.patch_exporter import SUPPORTED_PATCH_RESOURCE_TYPES
from app.services.resource_store import list_resources

from ._baseline import stage_patch5_baseline
from ._logging import log
from ._paths import wow_dbc_dir

_GAME_ASSET_EXTENSIONS = {".m2", ".blp", ".anim", ".skin", ".phys"}
_NON_GAME_ASSET_EXTENSIONS = {".png", ".gif", ".jpg", ".jpeg", ".txt", ".md", ".ini"}

# 图标在 MPQ 内的目录（与客户端一致，路径大小写不敏感）
MPQ_ICON_DIR = Path("Interface") / "icons"


def _copy_assets_to_staging(
    assets: dict[str, Any],
    staging: Path,
    client_state: ClientState | None = None,
) -> tuple[list[Path], list[dict[str, Any]]]:
    """将任务的客户端资源按原始目录结构复制到 MPQ staging。

    只复制**客户端真正会读的文件**（assets.json 里的 client_files 闭包）：
    模型 → 皮肤 → 贴图 → 外部动画。素材目录里其余文件（同一家族的其它模型
    变体、客户端不加载的 `*_lod01.skin`、下划线命名的动画）不发——它们会
    覆盖客户端官方档案里的同名资源（坐骑 0323 曾连带替换掉官方原龙的四套
    模型）。闭包解析不出来时才退回整目录复制。

    客户端（发行方档案）已有的图标不再重复打包——补丁里的同名文件会覆盖
    客户端版本，白白把客户端的贴图换掉。我们自己的旧补丁不算「客户端已有」：
    玩家删掉旧补丁换新补丁后，那些图标就没人提供了。

    Returns:
        (写入的相对路径列表, 跳过的图标清单)。
    """
    written: list[Path] = []
    skipped: list[dict[str, Any]] = []

    source_dir = settings.project_root / (assets.get("source_dir") or "")
    if source_dir.exists():
        creature_root = staging / "creature"
        creature_root.mkdir(parents=True, exist_ok=True)
        for src, rel in _closure_sources(assets, source_dir):
            dst = creature_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            written.append(Path("creature") / rel)

    icon_root = staging / "Interface" / "icons"
    icon_root.mkdir(parents=True, exist_ok=True)
    copied_icons: set[Path] = set()
    for icon in assets.get("icon_files", []):
        rel_path = icon.get("relative_path")
        if not rel_path:
            continue
        src = settings.project_root / rel_path
        if not src.exists() or src in copied_icons:
            continue
        if client_state is not None:
            existing = client_state.resolve_asset(f"Interface/icons/{src.name}", scope="publisher")
            if existing is not None:
                skipped.append(
                    {
                        "path": f"Interface/icons/{src.name}",
                        "reason": "client_already_has",
                        "source": existing.archive.label,
                    }
                )
                continue
        dst = icon_root / src.name
        shutil.copy2(src, dst)
        copied_icons.add(src)
        written.append(Path("Interface") / "icons" / src.name)

    return written, skipped


def _closure_sources(assets: dict[str, Any], source_dir: Path) -> list[tuple[Path, Path]]:
    """要复制进 staging 的客户端文件（源路径 → 相对素材目录的路径）。

    闭包可用时只取闭包内文件；闭包解析不出来（模型找不到）时退回整目录复制，
    保持旧行为。
    """
    client_files = assets.get("client_files") or []
    if assets.get("closure_resolved") and client_files:
        pairs: list[tuple[Path, Path]] = []
        for entry in client_files:
            src = settings.project_root / entry["relative_path"]
            if not src.is_file():
                continue
            rel = Path(entry["mpq_path"]).relative_to("creature")
            pairs.append((src, rel))
        return pairs

    pairs = []
    for src in sorted(source_dir.rglob("*")):
        if not src.is_file():
            continue
        ext = src.suffix.lower()
        if ext in _NON_GAME_ASSET_EXTENSIONS or ext not in _GAME_ASSET_EXTENSIONS:
            continue
        pairs.append((src, src.relative_to(source_dir)))
    return pairs


def _manifest_kind(rel: Path) -> str:
    """按归档内路径判定清单条目类型。"""
    parts = rel.parts
    if parts[:1] == ("DBFilesClient",):
        return "dbc"
    if parts[:2] == ("Interface", "icons"):
        return "icon"
    return "asset"


def _verify_closure(contexts: Sequence[JobContext], job_assets: dict[str, list[Path]]) -> None:
    """校验每个任务的闭包文件都进了 staging。

    闭包决定「客户端会读哪些文件」，少一个就等于白模或读不到动画。这道闸
    兜的是打包环节自己的错漏（复制路径写错、文件被跳过），不是素材本身
    的问题（素材缺文件由 `verify mounts` 审计）。

    Raises:
        MountPatchBuilderError: 有闭包文件没进 staging。
    """
    for ctx in contexts:
        expected = {
            entry["mpq_path"]
            for entry in (ctx.assets.get("client_files") or [])
            if entry.get("mpq_path")
        }
        if not expected:
            continue
        staged = {path.as_posix() for path in job_assets.get(ctx.job_id, [])}
        absent = sorted(expected - staged)
        if absent:
            raise MountPatchBuilderError(
                f"资源闭包不完整，客户端会读的文件没进补丁：{ctx.job_id} 缺 {absent}",
                job_ids=[ctx.job_id],
            )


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


def build_mpq(
    contexts: list[JobContext],
    sql_files: list[Path],
    dry_run: bool = False,
    resources: Sequence[Resource] | None = None,
    obfuscation: str = "none",
    client_state: ClientState | None = None,
    mode: BatchMode = "staging",
    manifest_extra: dict[str, Any] | None = None,
    retired_auto: Mapping[str, Sequence[int]] | None = None,
) -> tuple[Path, dict[str, list[Path]], dict[str, Any]]:
    """构建批次 MPQ 并持久化 manifest.json。

    Args:
        contexts: 要处理的任务上下文列表。
        sql_files: 已生成的 SQL 文件路径列表（可能为空，表示所有资源 SQL 均已存在）。
        dry_run: 为 True 时只返回路径，不创建文件。
        resources: 全量资源（mount + pet），用于确定图标基础设施要携带的贴图；
            缺省时从资源仓库加载全部受支持类型。
        obfuscation: 混淆等级，"basic" 时打包后剥除档案内 (listfile)/(attributes)。
        client_state: 客户端状态视图；缺省取进程级单例。用于把客户端生效的
            DBC 行并入我们发布的表（补丁不能让客户端内容变少），以及跳过
            客户端已有的图标。
        mode: 批次身份——staging（调试构建）/ production（``--release``，唯一可
            publish 的来源）；写入 manifest，无 mode 的历史批次按 staging 对待。
        manifest_extra: 追加进 manifest 的字段（发布构建用它记录阵容收缩等）。
        retired_auto: ``--release`` 修剪掉的非阵容行 {表名: ID}；合并时按退役处理
            （不并回），调用方同时把它写进 manifest 供 publish 行保全校验。

    Returns:
        (mpq_path, {job_id: [相对路径列表]}, 批次清单 dict)
    """
    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    mpq_dir = patch_paths.mpq_dir() / timestamp
    mpq_path = mpq_dir / patch_paths.MPQ_FILENAME
    staging = mpq_dir / "staging"

    manifest: dict[str, Any] = {
        "batch": timestamp,
        "mpq": patch_paths.MPQ_FILENAME,
        "mode": mode,
        "obfuscation": obfuscation,
        "generated_at": datetime.now(UTC).isoformat(),
        "jobs": [ctx.job_id for ctx in contexts],
        "files": [],
    }
    manifest.update(manifest_extra or {})
    if dry_run:
        return mpq_path, {}, manifest

    mpq_dir.mkdir(parents=True, exist_ok=True)
    # patch-6 在 patch-5 全量内容基线上打包：基线文件先铺满 staging，管线文件
    # （DBC 合并结果 / 图标 / 资产闭包）按同路径覆盖。玩家删掉 patch-5 后
    # 最新补丁单包自足，1 年的 MCC 历史内容不丢。
    manifest["patch5_baseline"] = stage_patch5_baseline(staging)
    state = client_state if client_state is not None else get_client_state()

    dbc_staging = staging / "DBFilesClient"
    dbc_staging.mkdir(parents=True, exist_ok=True)
    # Vehicle.dbc 不属必需集：仅当批次内存在载具坐骑（或自建载具记录的计划）时才打包，
    # 避免每个 MPQ 无条件携带 412 条官方载具记录。
    dbc_files = list(REQUIRED_DBC_FILES)
    plan_dbc_names = {plan_file.dbc_file for ctx in contexts for plan_file in ctx.dbc_plan.plans}
    any_vehicle = any(getattr(ctx.resource, "vehicle", None) is not None for ctx in contexts)
    # 复用官方 312/315 的载具坐骑不生成 Vehicle.dbc 计划，但仍需整套发送：
    # 客户端的 Vehicle.dbc 来自历史补丁（内容是现代提取版，312 行引用 BFA 座位
    # 2764/2765），而 VehicleSeat 等表若仍用客户端官方版就找不到这些行 →
    # 挂件上车即除零崩溃（2026-11-24 雷龙事故）。四张载具表必须同源配套。
    if VEHICLE.name in plan_dbc_names or any_vehicle:
        for family in VEHICLE_DBC_FAMILY:
            if family not in dbc_files:
                dbc_files.append(family)
    dbc_merge_results: list[dict[str, Any]] = []
    retired = RetiredRows.load(auto=retired_auto)
    for dbc_name in dbc_files:
        src = wow_dbc_dir() / dbc_name
        if not src.exists():
            continue
        # MPQ 的 DBC 是整文件覆盖：我们发布的表必须是客户端生效表的超集，
        # 否则补丁会把客户端已有的行删掉（2026-11-29 远征补给包图标消失即此因）。
        try:
            merged = merge_client_table(
                dbc_name, src, dbc_staging / dbc_name, state, retired=retired
            )
        except DbcMergeError as exc:
            raise MountPatchBuilderError(f"DBC 合并失败：{exc}") from exc
        dbc_merge_results.append(merged.to_dict())
    manifest["client_state"] = {
        "available": state.available,
        "publisher_archives": [
            {"label": a.label, "role": a.role.value, "path": str(a.path)}
            for a in state.publisher_archives()
        ],
        "baseline": [
            {"label": a.label, "patch_number": a.priority, "path": str(a.path)}
            for a in state.published_archives()
        ],
        "tables": dbc_merge_results,
    }

    if resources is None:
        resources = [
            resource
            for resource_type in SUPPORTED_PATCH_RESOURCE_TYPES
            for resource in list_resources(resource_type)
        ]
    icon_infra = stage_icon_infrastructure(staging, resources, client_state=state)
    if icon_infra["missing"]:
        manifest["missing_icons"] = icon_infra["missing"]
    if icon_infra.get("skipped"):
        manifest["skipped_existing_icons"] = icon_infra["skipped"]
    # 图标基础设施表（SpellIcon/ItemDisplayInfo）同样并入了客户端的行
    manifest["client_state"]["tables"].extend(icon_infra.get("dbc_merged", []))

    job_assets: dict[str, list[Path]] = {}
    skipped_icons: list[dict[str, Any]] = list(icon_infra.get("skipped", []))
    closure_summary: list[dict[str, Any]] = []
    for ctx in contexts:
        written, skipped = _copy_assets_to_staging(ctx.assets, staging, client_state=state)
        job_assets[ctx.job_id] = written
        skipped_icons.extend(skipped)
        closure_summary.append(
            {
                "job_id": ctx.job_id,
                "model": ctx.resource.dbc.creature_model_data.model_name,
                "resolved": bool(ctx.assets.get("closure_resolved")),
                "files": len(ctx.assets.get("client_files") or []),
                "missing": ctx.assets.get("closure_missing") or [],
                "excluded": ctx.assets.get("closure_excluded") or [],
            }
        )
    if skipped_icons:
        manifest["skipped_existing_icons"] = skipped_icons

    _verify_closure(contexts, job_assets)
    manifest["closure"] = closure_summary

    manifest["files"] = _manifest_files(staging)

    # mpqcli 的逐文件进度走 stderr：子进程直接写 fd，redirect_stdout 管不到它，
    # 落到 stdout 会污染 `--json` 的机读输出。
    subprocess.run(
        [
            str(patch_paths.mpqcli_path()),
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

    if obfuscation == "basic":
        log("混淆 MPQ（剥除 (listfile)/(attributes)）...")
        try:
            obfuscate_mpq_file(mpq_path)
        except MpqObfuscationError as exc:
            raise MountPatchBuilderError(
                f"MPQ 混淆失败：{exc}", job_ids=[ctx.job_id for ctx in contexts]
            ) from exc

    save_json(mpq_dir / "manifest.json", manifest)

    readme = mpq_dir / "readme.txt"
    mount_names = ", ".join(ctx.resource.official_db.name or ctx.job_id for ctx in contexts)
    sql_section = "\n".join(f"SQL: {f}" for f in sql_files) or "SQL: (无新增)"
    readme.write_text(
        f"Patch: {patch_paths.MPQ_FILENAME}\n"
        f"Generated: {datetime.now(UTC).isoformat()}\n"
        f"Mode: {mode}\n"
        f"Baseline: patch-zhCN-5.mpq（全量内容基线，本补丁已含其全部内容）\n"
        f"{sql_section}\n"
        f"Jobs: {', '.join(ctx.job_id for ctx in contexts)}\n"
        f"Mounts: {mount_names}\n",
        encoding="utf-8",
    )

    return mpq_path, job_assets, manifest
