"""分发站点服务：以 workspace/dist/ 为玩家下载真相源。

发布（publish）落盘即上架：dist 下带 manifest.json 的批次对玩家可见，
无需任何推送动作。changelog 的真相源是批次目录下的 changelog.md 文件
（manifest 中不存冗余字段），元数据修改同步回写该文件。
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from app.core import paths
from app.patches.constants import MAX_LOADABLE_PATCH_NUMBER
from app.patches.store import PatchStoreError, load_batch_manifest

# PATCH-able 元数据字段（changelog 真相源是 changelog.md 文件）
EDITABLE_META_FIELDS = ("changelog", "mount_count", "file_count", "generated_at")


class DistSiteError(Exception):
    """分发站点操作失败（批次不存在/非法等）。"""


class BatchNotFoundError(DistSiteError):
    """批次不存在。"""


def _batch_meta(batch_dir: Path) -> dict[str, Any]:
    """读取批次 manifest 的对外字段，manifest 缺失/损坏时仅报基本盘。

    对外字段名与旧分发站 meta.json 保持兼容（size_bytes/md5 来自
    manifest 的 patch_* 字段）。
    """
    manifest = load_batch_manifest(batch_dir)
    data = manifest.data
    meta: dict[str, Any] = {
        "batch": data.get("batch") or batch_dir.name,
        "obfuscation": manifest.obfuscation,
        "generated_at": manifest.generated_at,
        "mount_count": data.get("mount_count"),
        "file_count": data.get("file_count"),
        "patch_number": manifest.patch_number,
        "patch_file": manifest.patch_file,
        "size_bytes": data.get("patch_size_bytes"),
        "md5": data.get("patch_md5"),
        "sha256": data.get("patch_sha256"),
    }
    mpq = next(batch_dir.glob(paths.PUBLISHED_PATCH_GLOB), None)
    meta["has_mpq"] = mpq is not None
    meta["has_changelog"] = (batch_dir / "changelog.md").is_file()
    return meta


def _is_listed(batch_dir: Path) -> bool:
    """玩家可见判定：manifest 存在且含发布信息（patch_number）。

    构建产物落在 workspace/mpq/，只有发布到 dist 才会写 patch_number，
    以此区分「已上架」与「临时/失败目录」。
    """
    return load_batch_manifest(batch_dir).patch_number is not None


def list_batches(listed_only: bool = True) -> list[dict[str, Any]]:
    """列出 dist 下全部批次摘要（按批次名升序）。"""
    items: list[dict[str, Any]] = []
    for batch_dir in paths.batch_dirs(paths.dist_dir()):
        meta = _batch_meta(batch_dir)
        if listed_only and not _is_listed(batch_dir):
            continue
        items.append(meta)
    return items


def list_admin_batches() -> dict[str, Any]:
    """Admin 视角批次清单：全部批次 + 孤儿目录（无合法批次名）。"""
    batches = list_batches(listed_only=False)
    dist_dir = paths.dist_dir()
    if not dist_dir.exists():
        return {"batches": batches, "orphans": []}
    known = {b["batch"] for b in batches}
    orphans = [
        entry.name
        for entry in sorted(dist_dir.iterdir())
        if entry.is_dir() and entry.name not in known
    ]
    return {"batches": batches, "orphans": orphans}


def get_batch(batch: str) -> dict[str, Any]:
    """读取单个批次元数据。

    Raises:
        BatchNotFoundError: 批次名非法或目录不存在。
    """
    _validate_batch_name(batch)
    batch_dir = paths.dist_dir() / batch
    if not batch_dir.is_dir():
        raise BatchNotFoundError(f"批次 {batch} 不存在")
    return _batch_meta(batch_dir)


def read_changelog(batch: str) -> str:
    """读取批次玩家公告（changelog.md 真相源）。

    Raises:
        BatchNotFoundError: 批次不存在或没有 changelog。
    """
    _validate_batch_name(batch)
    path = paths.dist_dir() / batch / "changelog.md"
    if not path.is_file():
        raise BatchNotFoundError(f"批次 {batch} 没有 changelog")
    return path.read_text(encoding="utf-8")


def update_batch_meta(batch: str, updates: dict[str, Any]) -> dict[str, Any]:
    """更新批次可编辑元数据；changelog 写回 changelog.md 文件。

    Args:
        batch: 批次名。
        updates: 仅含 EDITABLE_META_FIELDS 中非空字段的字典。

    Returns:
        更新后的批次元数据。

    Raises:
        BatchNotFoundError: 批次不存在。
        DistSiteError: 更新字段为空或 manifest 损坏。
    """
    current = get_batch(batch)
    if not updates:
        raise DistSiteError("没有要更新的字段")

    batch_dir = paths.dist_dir() / batch
    if "changelog" in updates:
        changelog_path = batch_dir / "changelog.md"
        changelog_path.write_text(str(updates["changelog"]), encoding="utf-8")
        current["has_changelog"] = True

    try:
        manifest = load_batch_manifest(batch_dir, strict=True)
    except PatchStoreError as exc:
        raise DistSiteError(f"批次 {batch} manifest 缺失或损坏，无法更新：{exc}") from exc

    changed = False
    for field in ("mount_count", "file_count", "generated_at"):
        if field in updates:
            manifest.data[field] = updates[field]
            changed = True
    if changed:
        manifest.save()

    return _batch_meta(batch_dir)


def delete_batch(batch: str) -> dict[str, Any]:
    """下线批次：删除整个批次目录（玩家立即不可见）。

    Returns:
        {batch, existed, freed_bytes}。
    """
    _validate_batch_name(batch)
    batch_dir = paths.dist_dir() / batch
    if not batch_dir.is_dir():
        return {"batch": batch, "existed": False, "freed_bytes": 0}
    freed = sum(f.stat().st_size for f in batch_dir.rglob("*") if f.is_file())
    shutil.rmtree(batch_dir)
    return {"batch": batch, "existed": True, "freed_bytes": freed}


def build_dist_tree() -> dict[str, Any]:
    """构建玩家下载树：根节点下每批次一个目录节点 + MPQ 文件节点。

    节点形状与旧分发站 /api/dist/tree 一致（name/path/type/meta/children），
    path 相对 dist 根，下载端点据此解析。
    """
    root: dict[str, Any] = {
        "name": "root",
        "path": "",
        "type": "dir",
        "meta": None,
        "children": [],
    }
    dist_dir = paths.dist_dir()

    for meta in list_batches(listed_only=True):
        batch = str(meta["batch"])
        batch_dir = dist_dir / batch
        children: list[dict[str, Any]] = []
        for entry in sorted(batch_dir.iterdir()):
            if not entry.is_file():
                continue
            if entry.suffix.lower() == ".mpq":
                children.append(
                    {
                        "name": entry.name,
                        "path": f"{batch}/{entry.name}",
                        "type": "file",
                        "meta": {
                            "size_bytes": entry.stat().st_size,
                            "md5": meta.get("md5"),
                            "sha256": meta.get("sha256"),
                            "patch_number": meta.get("patch_number"),
                        },
                        "children": [],
                    }
                )
            elif entry.name == "readme.txt":
                children.append(
                    {
                        "name": entry.name,
                        "path": f"{batch}/{entry.name}",
                        "type": "file",
                        "meta": {"size_bytes": entry.stat().st_size},
                        "children": [],
                    }
                )
        root["children"].append(
            {
                "name": batch,
                "path": batch,
                "type": "dir",
                "meta": meta,
                "children": children,
            }
        )
    return root


def resolve_download(path: str) -> Path:
    """把树内相对路径安全解析为 dist 下真实文件路径（仅 .mpq）。

    Raises:
        DistSiteError: 路径穿越、目录、非 .mpq 文件或文件不存在。
    """
    if "\x00" in path:
        raise DistSiteError("非法路径")
    dist_root = paths.dist_dir().resolve()
    target = (dist_root / path).resolve()
    if not target.is_relative_to(dist_root):
        raise DistSiteError("路径越界")
    if target.is_dir() or not target.is_file():
        raise DistSiteError(f"文件不存在：{path}")
    if target.suffix.lower() != ".mpq":
        raise DistSiteError("仅允许下载 .mpq 文件")
    return target


# --------------------------------------------------------------- 调试补丁

# 构建产物（调试补丁）目录与固定文件名：publish 前的批次落在这里，
# 供测试客户端下载验证；转正（publish）后才进入 dist 对玩家可见。
DEBUG_MPQ_FILENAME = "patch-mounts.mpq"
# 下载时可选的保存名：必须是客户端会加载的编号槽位（1-9）
DEBUG_SAVE_NAME_RE = re.compile(
    rf"^{re.escape(paths.PUBLISHED_PATCH_PREFIX)}[1-{MAX_LOADABLE_PATCH_NUMBER}]\.mpq$"
)


def list_debug_batches() -> list[dict[str, Any]]:
    """列出 workspace/mpq/ 下的调试批次摘要（按批次名升序）。

    只列带 patch-mounts.mpq 的批次——清单的意义是供测试者下载，
    没有产物的构建残留列出来只会误导。``--release`` 产出的 production
    批次走 publish 进 dist 对玩家可见，不进调试清单；无 mode 的历史批次
    按调试批次对待。
    """
    items: list[dict[str, Any]] = []
    for batch_dir in paths.batch_dirs(paths.mpq_dir()):
        mpq = batch_dir / DEBUG_MPQ_FILENAME
        if not mpq.is_file():
            continue
        manifest = load_batch_manifest(batch_dir)
        if manifest.mode == "production":
            continue
        items.append(
            {
                "batch": batch_dir.name,
                "generated_at": manifest.generated_at,
                "mount_count": manifest.get("mount_count"),
                "file_count": manifest.get("file_count"),
                "has_mpq": True,
                "size_bytes": mpq.stat().st_size,
                "mode": manifest.mode,
            }
        )
    return items


def resolve_debug_download(batch: str, filename: str | None = None) -> tuple[Path, str]:
    """解析调试补丁下载：返回 (真实文件路径, 附件保存名)。

    Args:
        batch: 构建批次名（workspace/mpq/ 下）。
        filename: 可选保存名，必须是客户端会加载的编号槽位名
            （``patch-zhCN-[1-9].mpq``），方便测试者用可加载名直接保存；
            缺省用构建产物名 patch-mounts.mpq。

    Raises:
        BatchNotFoundError: 批次名非法或不存在。
        DistSiteError: 调试 MPQ 不存在或保存名不合法。
    """
    _validate_batch_name(batch)
    mpq = paths.mpq_dir() / batch / DEBUG_MPQ_FILENAME
    if not mpq.is_file():
        raise BatchNotFoundError(f"调试批次 {batch} 没有 {DEBUG_MPQ_FILENAME}")
    if filename is not None and not DEBUG_SAVE_NAME_RE.match(filename):
        raise DistSiteError(f"非法保存名（须为 patch-zhCN-[1-9].mpq）：{filename}")
    return mpq, (filename or DEBUG_MPQ_FILENAME)


def _validate_batch_name(batch: str) -> None:
    if not paths.is_batch_name(batch):
        raise BatchNotFoundError(f"非法批次名：{batch}")
