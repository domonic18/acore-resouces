"""MPQ 资产闭包入 staging 与闭包完整性校验。

把各任务 assets.json 解析出的客户端文件闭包按原始目录结构复制进 staging
（``copy_assets_to_staging``），并在打包前核对闭包文件全部到位
（``verify_closure``）。图标基础设施的携带策略不在这里——见
``app.patches.icon_infra``。
"""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.patches.client_state import ClientState
from app.patches.context import JobContext
from app.patches.errors import MountPatchBuilderError
from app.patches.icon_infra import MPQ_ICON_DIR

_GAME_ASSET_EXTENSIONS = {".m2", ".blp", ".anim", ".skin", ".phys"}
_NON_GAME_ASSET_EXTENSIONS = {".png", ".gif", ".jpg", ".jpeg", ".txt", ".md", ".ini"}


def copy_assets_to_staging(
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

    # source_dir 为空 = 任务没有素材目录（原生外观变装等无模型资源），不复制任何
    # 模型文件；绝不能退化成从项目根整目录复制（会把整个 sources/ 拖进补丁）。
    source_dir_rel = assets.get("source_dir")
    source_dir = settings.project_root / source_dir_rel if source_dir_rel else None
    if source_dir is not None and source_dir.exists():
        creature_root = staging / "creature"
        creature_root.mkdir(parents=True, exist_ok=True)
        for src, rel in _closure_sources(assets, source_dir):
            dst = creature_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            written.append(Path("creature") / rel)

    icon_root = staging / MPQ_ICON_DIR
    icon_root.mkdir(parents=True, exist_ok=True)
    copied_icons: set[Path] = set()
    for icon in assets.get("icon_files", []):
        rel_path = icon.get("relative_path")
        if not rel_path:
            continue
        src = settings.project_root / rel_path
        if not src.exists() or src in copied_icons:
            continue
        mpq_rel = (MPQ_ICON_DIR / src.name).as_posix()
        if client_state is not None:
            existing = client_state.resolve_asset(mpq_rel, scope="publisher")
            if existing is not None:
                skipped.append(
                    {
                        "path": mpq_rel,
                        "reason": "client_already_has",
                        "source": existing.archive.label,
                    }
                )
                continue
        shutil.copy2(src, icon_root / src.name)
        copied_icons.add(src)
        written.append(MPQ_ICON_DIR / src.name)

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


def verify_closure(contexts: Sequence[JobContext], job_assets: dict[str, list[Path]]) -> None:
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


def closure_summary_entry(ctx: JobContext) -> dict[str, Any]:
    """manifest.closure 的单任务条目。"""
    return {
        "job_id": ctx.job_id,
        "model": ctx.resource.dbc.creature_model_data.model_name,
        "resolved": bool(ctx.assets.get("closure_resolved")),
        "files": len(ctx.assets.get("client_files") or []),
        "missing": ctx.assets.get("closure_missing") or [],
        "excluded": ctx.assets.get("closure_excluded") or [],
    }
