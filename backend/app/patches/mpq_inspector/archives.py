"""MPQ 档案定位与档案级操作。

档案根目录白名单（防目录穿越）、档案内路径校验、mpqcli 底层访问，以及
档案列表 / 删除和批次伴随文件（manifest.json / listfile.txt / changelog.md）
的查找——manifest 发布时随附复制到 dist，历史 dist 批次回 mpq 侧查找。
"""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core import paths
from app.core.config import settings
from app.core.path_display import display_path
from app.patches import store
from app.patches.exporter import get_patch_job, update_patch_job_status
from app.patches.store import BatchManifest

# workspace 相对路径 {来源目录}/{批次}/{文件名}.mpq 至少三段
MIN_ARCHIVE_PATH_PARTS = 3
MAX_INNER_PATH_LENGTH = 500
MPQCLI_TIMEOUT = 30
CHANGELOG_NAME = "changelog.md"


class MpqArchiveNotFoundError(FileNotFoundError):
    """档案不存在或不在允许的根目录内。"""


class MpqFileNotFoundError(FileNotFoundError):
    """档案内路径不存在。"""


class MpqInvalidPathError(ValueError):
    """档案内路径非法（含 .. / 绝对路径 / 空段）。"""


class MpqInspectionError(ValueError):
    """mpqcli 执行失败、超时或混淆档案无法枚举。"""


def archive_roots() -> dict[str, Path]:
    """档案根目录白名单：archive 参数以首段（mpq / dist）选择根，防目录穿越。"""
    return {"mpq": paths.mpq_dir(), "dist": paths.dist_dir()}


def run_mpqcli(args: list[str]) -> subprocess.CompletedProcess[str]:
    """执行 mpqcli 并捕获输出（超时保护），返回 CompletedProcess。

    Raises:
        MpqInspectionError: mpqcli 不存在或执行超时。
    """
    try:
        return subprocess.run(
            [str(paths.mpqcli_path()), *args],
            capture_output=True,
            text=True,
            timeout=MPQCLI_TIMEOUT,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise MpqInspectionError(f"mpqcli 执行失败：{exc}") from exc


def check_proc(proc: subprocess.CompletedProcess[str], what: str) -> None:
    """Mpqcli 非零退出即抛错（stderr 只保留末尾，避免刷屏）。"""
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()[-300:]
        raise MpqInspectionError(f"mpqcli 处理 {what} 失败（exit {proc.returncode}）：{stderr}")


def resolve_archive(rel: str) -> Path:
    """解析 archive 参数（workspace 相对路径，如 mpq/{batch}/{name}.mpq）。

    Raises:
        MpqArchiveNotFoundError: 路径段数不足、来源目录未知、不是 .mpq 文件，
            或解析后逃出根目录。
    """
    norm = rel.replace("\\", "/").strip("/")
    parts = norm.split("/") if norm else []
    if len(parts) < MIN_ARCHIVE_PATH_PARTS:
        raise MpqArchiveNotFoundError(f"MPQ 档案不存在：{rel}")
    root = archive_roots().get(parts[0])
    if root is None:
        raise MpqArchiveNotFoundError(f"未知的档案来源目录：{parts[0]!r}")
    candidate = root.joinpath(*parts[1:]).resolve()
    if candidate.suffix.lower() != ".mpq" or not candidate.is_file():
        raise MpqArchiveNotFoundError(f"MPQ 档案不存在：{rel}")
    try:
        candidate.relative_to(root.resolve())
    except ValueError as exc:
        raise MpqArchiveNotFoundError(f"档案不在允许的目录内：{rel}") from exc
    return candidate


def validate_inner_path(path: str) -> str:
    """校验归档内路径：反斜杠归一、拒绝空段与 ..。

    Raises:
        MpqInvalidPathError: 以 / 开头、含空段或 ..、或超长。
    """
    if path.startswith(("/", "\\")):
        raise MpqInvalidPathError(f"非法档案内路径：{path!r}")
    norm = path.replace("\\", "/").strip("/")
    if not norm or len(norm) > MAX_INNER_PATH_LENGTH:
        raise MpqInvalidPathError(f"非法档案内路径：{path!r}")
    for seg in norm.split("/"):
        if seg in ("", ".", ".."):
            raise MpqInvalidPathError(f"非法档案内路径：{path!r}")
    return norm


def find_batch_file(batch: str, filename: str) -> Path | None:
    """在两个档案根下查找批次伴随文件（manifest 发布时随附复制到 dist）。"""
    for root in archive_roots().values():
        candidate = root / batch / filename
        if candidate.is_file():
            return candidate
    return None


def load_manifest(batch: str) -> BatchManifest | None:
    """读取批次 manifest.json（mpq/dist 任一根，历史 dist 批次回 mpq 查找）。

    两个根下都没有文件返回 None；有文件但损坏时为空清单（``empty``）。
    """
    for root in archive_roots().values():
        candidate = root / batch / store.MANIFEST_JSON
        if candidate.is_file():
            return store.load_batch_manifest(candidate.parent)
    return None


def list_archives() -> dict[str, Any]:
    """列出 workspace/mpq 与 workspace/dist 下全部 MPQ 档案（含混淆等级）。

    Returns:
        {"total", "items": [{"name", "batch", "source", "rel_path", "abs_path",
        "size", "mtime", "obfuscation", "file_count", "has_manifest",
        "published", "mode"}]}，按 mtime 降序；mode 为 staging / production，
        分层上线前的历史批次为 None。
    """
    items: list[dict[str, Any]] = []
    for key, root in archive_roots().items():
        if not root.is_dir():
            continue
        for mpq in root.glob("*/*.mpq"):
            if key == "dist" and not mpq.name.startswith("patch-"):
                continue
            items.append(_archive_entry(key, mpq))
    items.sort(key=lambda item: item["mtime"], reverse=True)
    return {"total": len(items), "items": items}


def _archive_entry(key: str, mpq: Path) -> dict[str, Any]:
    """单个档案在 ``list_archives`` 里的条目（``key`` 为来源根 mpq / dist）。"""
    batch = mpq.parent.name
    manifest = load_manifest(batch)
    stat = mpq.stat()
    return {
        "name": mpq.name,
        "batch": batch,
        "source": key,
        "rel_path": f"{key}/{batch}/{mpq.name}",
        "abs_path": display_path(mpq),
        "size": stat.st_size,
        "mtime": datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
        "obfuscation": manifest.obfuscation if manifest else None,
        "file_count": len(manifest.files) if manifest else None,
        "has_manifest": manifest is not None,
        "has_changelog": find_batch_file(batch, CHANGELOG_NAME) is not None,
        "published": key == "dist",
        "mode": manifest.mode if manifest else None,
    }


def delete_archive(rel: str) -> dict[str, Any]:
    """删除一个 MPQ 档案。

    只删 MPQ 文件本身，保留同批次的 manifest.json / changelog.md / readme.txt
    ——它们是审计与玩家公告的存档。与推送成功后的本地清理语义一致。

    只允许删 workspace/mpq|dist 下的批次目录（路径穿越由 resolve_archive 挡住）。
    删除后同步清理引用该批次的补丁任务产物登记——登记指向已删文件会让
    产物清单里的链接失效，状态也会失真。

    Args:
        rel: 档案的 workspace 相对路径，如 dist/20261121_013605/patch-zhCN-7.mpq。

    Returns:
        含 deleted / batch / source / size_bytes / reset_jobs 的字典。

    Raises:
        MpqArchiveNotFoundError: 档案不存在、不在允许目录内，或批次目录结构异常。
    """
    mpq = resolve_archive(rel)
    batch_dir = mpq.parent
    source = next(
        (
            key
            for key, root in archive_roots().items()
            if root.resolve() == batch_dir.parent.resolve()
        ),
        None,
    )
    if source is None:
        raise MpqArchiveNotFoundError(f"批次目录不在允许的根目录下：{rel}")

    size_bytes = mpq.stat().st_size
    reset_jobs = _reset_jobs_for_batch(batch_dir.name)
    mpq.unlink()
    # 批次目录只剩元数据时一并清掉，避免留空目录
    if not any(batch_dir.iterdir()):
        batch_dir.rmdir()
    return {
        "deleted": rel,
        "batch": batch_dir.name,
        "source": source,
        "size_bytes": size_bytes,
        "reset_jobs": reset_jobs,
    }


def _reset_jobs_for_batch(batch: str) -> list[str]:
    """把引用该批次的补丁任务退回「待构建」，并清掉已失效的产物登记。

    Args:
        batch: 批次目录名。

    Returns:
        被重置的任务 ID 列表。
    """
    jobs_dir = settings.patch_jobs_dir
    if not jobs_dir.exists():
        return []

    reset: list[str] = []
    for job_dir in sorted(jobs_dir.iterdir()):
        if not job_dir.is_dir():
            continue
        manifest = get_patch_job(job_dir.name)
        if manifest is None:
            continue
        output = dict(manifest.artifacts.output)
        mpq_path = output.get("mpq")
        if not isinstance(mpq_path, str) or f"/{batch}/" not in mpq_path:
            continue
        output.pop("mpq", None)
        update_patch_job_status(
            job_dir.name,
            "requested",
            output_artifacts=output,
            summary=f"补丁产物已删除（批次 {batch}），需重新构建",
        )
        reset.append(job_dir.name)
    return reset


def read_changelog(archive_rel: str) -> dict[str, str]:
    """读取同批次 changelog.md（mpq/dist 双根查找），供查看器展示。

    Raises:
        MpqArchiveNotFoundError: 档案不存在。
        MpqFileNotFoundError: 批次没有 changelog.md（旧批次或未生成）。
    """
    archive = resolve_archive(archive_rel)
    batch = archive.parent.name
    path = find_batch_file(batch, CHANGELOG_NAME)
    if path is None:
        raise MpqFileNotFoundError(f"该批次没有变更日志：{batch}")
    return {"archive": archive.name, "batch": batch, "content": path.read_text(encoding="utf-8")}
