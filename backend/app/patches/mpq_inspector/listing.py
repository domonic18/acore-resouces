"""MPQ 档案内容清单：三级来源解析、层级树聚合、搜索与 mpqcli info 解析。

三级来源（见包 docstring）：① 同批次 manifest.json → ② 同批次 listfile.txt
→ ③ mpqcli list（依赖档案内 (listfile)，仅 none 混淆有效）。
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from app.patches.mpq_inspector.archives import (
    MpqInspectionError,
    check_proc,
    find_batch_file,
    load_manifest,
    resolve_archive,
    run_mpqcli,
    validate_inner_path,
)

logger = logging.getLogger(__name__)

SEARCH_LIMIT = 200

# StormLib 对无 (listfile) 档案枚举时返回的占位名（File00000000.xxx）。
# mpqcli list 对这类档案退出 0 且输出非空，必须识别后按「无法枚举」处理，
# 否则混淆档案会在查看页渲染出一堆假文件名。
_PLACEHOLDER_PATH_RE = re.compile(r"^File\d{8}\.xxx$", re.IGNORECASE)


def _normalize_list_lines(stdout: str) -> list[str]:
    """Mpqcli list 行归一：去空白、反斜杠转正斜杠、去空行。"""
    return [norm for line in stdout.splitlines() if (norm := line.strip().replace("\\", "/"))]


def list_paths(archive: Path, batch: str) -> tuple[list[dict[str, Any]], str]:
    """三级来源解析文件清单，返回 (文件条目, 来源名)，全部落空时抛「无法枚举」。

    Raises:
        MpqInspectionError: mpqcli 失败，或三级来源全部落空（混淆档案无构建清单）。
    """
    manifest = load_manifest(batch)
    if manifest and manifest.files:
        return manifest.files, "manifest"

    listfile = find_batch_file(batch, "listfile.txt")
    if listfile is not None:
        proc = run_mpqcli(["list", str(archive), "-l", str(listfile)])
        check_proc(proc, archive.name)
        paths = _normalize_list_lines(proc.stdout)
        if paths:
            return [{"path": p} for p in paths], "listfile"

    proc = run_mpqcli(["list", str(archive)])
    check_proc(proc, archive.name)
    paths = _normalize_list_lines(proc.stdout)
    if paths and not all(_PLACEHOLDER_PATH_RE.match(p) for p in paths):
        return [{"path": p} for p in paths], "mpq"

    raise MpqInspectionError("无法枚举档案内容（混淆档案缺少构建清单），请重新构建批次")


def _children(files: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    """从扁平路径清单聚合 prefix 下的一级子项（目录在前，不区分大小写排序）。"""
    prefix_slash = f"{prefix}/" if prefix else ""
    children: dict[str, dict[str, Any]] = {}
    for entry in files:
        path = entry["path"]
        if prefix_slash and not path.startswith(prefix_slash):
            continue
        rest = path[len(prefix_slash) :] if prefix_slash else path
        if not rest:
            continue
        seg, _, tail = rest.partition("/")
        if tail:
            node = children.setdefault(
                seg, {"name": seg, "path": f"{prefix_slash}{seg}", "type": "dir", "file_count": 0}
            )
            node["file_count"] += 1
        else:
            children[seg] = {
                "name": seg,
                "path": path,
                "type": "file",
                "size": entry.get("size_bytes"),
                "kind": entry.get("kind"),
            }
    return sorted(children.values(), key=lambda c: (c["type"] != "dir", c["name"].lower()))


def get_archive_info(archive_rel: str) -> dict[str, str]:
    """Mpqcli info 输出解析为键值 dict（键小写、空格转连字符）。

    Raises:
        MpqArchiveNotFoundError: 档案不存在。
        MpqInspectionError: mpqcli 失败。
    """
    archive = resolve_archive(archive_rel)
    proc = run_mpqcli(["info", str(archive)])
    check_proc(proc, archive.name)
    info: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            info[key.strip().lower().replace(" ", "-")] = value.strip()
    return info


def _search_matches(files: list[dict[str, Any]], search: str) -> list[dict[str, Any]]:
    """按 search 对扁平路径做不区分大小写的子串匹配。"""
    query = search.lower()
    return [f for f in files if query in f["path"].lower()]


def _file_entries(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把清单条目映射为查看页的文件节点。"""
    return [
        {
            "name": f["path"].rsplit("/", 1)[-1],
            "path": f["path"],
            "type": "file",
            "size": f.get("size_bytes"),
            "kind": f.get("kind"),
        }
        for f in files
    ]


def list_files(archive_rel: str, *, prefix: str = "", search: str | None = None) -> dict[str, Any]:
    """列出档案内容：prefix 一级子项（懒加载层级树）或 search 扁平匹配。

    Returns:
        {"archive", "rel_path", "source", "obfuscation", "total_files",
        "prefix"?, "entries": [{"name", "path", "type", "size?", "kind?",
        "file_count"?}], "archive_info"?}。

    Raises:
        MpqArchiveNotFoundError: 档案不存在。
        MpqInspectionError: mpqcli 失败或混淆档案无法枚举。
    """
    archive = resolve_archive(archive_rel)
    batch = archive.parent.name
    files, source = list_paths(archive, batch)
    manifest = load_manifest(batch)

    result: dict[str, Any] = {
        "archive": archive.name,
        "rel_path": archive_rel,
        "source": source,
        "obfuscation": manifest.obfuscation if manifest else None,
        "total_files": len(files),
    }
    try:
        result["archive_info"] = get_archive_info(archive_rel)
    except MpqInspectionError:
        logger.warning("mpqcli info 失败，省略档案元信息：%s", archive_rel)

    if search:
        matched = _search_matches(files, search)
        result["entries"] = _file_entries(matched[:SEARCH_LIMIT])
        result["truncated"] = len(matched) > SEARCH_LIMIT
        return result

    norm_prefix = validate_inner_path(prefix) if prefix else ""
    result["prefix"] = norm_prefix
    result["entries"] = _children(files, norm_prefix)
    return result
