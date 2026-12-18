"""工作区中间产物清理服务。

清理目标限定为白名单目录，真相源与 `workspace/dist/` 永不在范围内：
- `workspace/patch-jobs/{job_id}/`（任务记录）——默认不碰，`include_jobs=True`
  才纳入；requested、发布阵容、所在调试批次本次仍保留的 generated 任务永不
  删除——阵容是 `patch_lineup.derive_lineup()` 从 YAML 推出的，
  ``patch build --release`` 直接以这些任务目录为输入，删了下次发布就得重建；
  `generated` 是每次构建后的终态，不能单独当「在调」判据
- `workspace/mpq/{batch}/`（未发布的批次构建产物）
- `workspace/reports/{batch}/`（未发布的批次校验报告）——已归档批次的报告
  跟随归档留存；构建收尾的自动修剪（`prune_build_batches`）不碰归档相关
  的任何内容，留存只由 `patch clean` 决定
- `workspace/dist-superseded/{batch}/`（发布同编号时归档的旧正式版）——
  按批次名倒序保留最近 `SUPERSEDED_RETAIN` 份作回滚点，超出部分清理

安全约定：
- 默认 dry-run（`execute=False` 只预览不删除）；
- 构建运行中拒绝清理（`build_runner.get_build_status`）；
- 发布批次（manifest ``mode=production``）永不清理，`include_published=True`
  也不行——它是 ``patch publish`` 的唯一来源；
- 已发布批次（dist 中存在对应产物）默认跳过，需 `include_published=True` 才包含；
- 最新 `keep_latest` 个未发布调试批次受保护（待部署/实机验证，默认 1）；
- 删除逐目录容错，单个目录失败不中断整体清理。
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services import patch_lineup
from app.services.build_runner import get_build_status
from app.services.patch_publisher import SUPERSEDED_RETAIN, is_batch_published

logger = logging.getLogger(__name__)

PATCH_JOBS_DIR = settings.patch_jobs_dir
MPQ_DIR = settings.project_root / "workspace" / "mpq"
REPORTS_DIR = settings.project_root / "workspace" / "reports"
DIST_DIR = settings.project_root / "workspace" / "dist"
DIST_SUPERSEDED_DIR = settings.project_root / "workspace" / "dist-superseded"

# 与 patch_exporter 的任务 ID 命名一致：{resource_type}_{id:04d}
JOB_ID_PATTERN = re.compile(r"^[a-z]+_\d{4}$")
# 批次目录名：构建时间戳 YYYYMMDD_HHMMSS
BATCH_DIR_PATTERN = re.compile(r"^\d{8}_\d{6}$")

PROTECTED_REASON = "保留最新批次（待部署/验证）"
PRODUCTION_REASON = "发布批次（production）"
OPEN_JOB_REASON = "任务进行中（requested）"
DEBUGGING_JOB_REASON = "在调任务（所在调试批次保留中）"
LINEUP_JOB_REASON = "发布阵容任务"


class WorkspaceCleanerError(Exception):
    """工作区清理过程中的通用错误。"""


def _display_path(path: Path) -> str:
    """优先返回相对项目根的路径，便于与 job.json 产物路径对齐。"""
    try:
        return str(path.relative_to(settings.project_root))
    except ValueError:
        return str(path)


def _dir_size_bytes(path: Path) -> int:
    """累加目录内全部文件大小，容忍遍历期间的并发消失。"""
    total = 0
    try:
        for item in path.rglob("*"):
            try:
                if item.is_file():
                    total += item.stat().st_size
            except OSError:
                continue
    except OSError:
        pass
    return total


def _target(path: Path, reason: str) -> dict[str, Any]:
    return {"path": _display_path(path), "size_bytes": _dir_size_bytes(path), "reason": reason}


def _expired(path: Path, cutoff: float | None) -> bool:
    """目录是否已过清理期限；``cutoff`` 为 None 表示不限。

    扫描期间目录被并发删除时按「未到期」处理——宁可不删，也不因竞态报错。
    """
    if cutoff is None:
        return True
    try:
        return path.stat().st_mtime < cutoff
    except OSError:
        return False


def _batch_dirs(parent: Path, *, reverse: bool = False) -> list[Path]:
    """parent 下符合批次命名的目录，按名字（= 构建时间戳）排序。"""
    if not parent.exists():
        return []
    found = [d for d in parent.iterdir() if d.is_dir() and BATCH_DIR_PATTERN.match(d.name)]
    return sorted(found, key=lambda d: d.name, reverse=reverse)


def _is_production_batch(batch_dir: Path) -> bool:
    """批次 manifest 声明 ``mode=production``（``--release`` 构建）。

    manifest 落在 mpq/{批次}/，reports/{批次}/ 下没有同名文件时沿 mpq/ 与
    dist/ 回查，保证同一批次在三处的判定一致。
    """
    candidates = (batch_dir, MPQ_DIR / batch_dir.name, DIST_DIR / batch_dir.name)
    return any(patch_lineup.batch_mode(candidate) == "production" for candidate in candidates)


def _protected_latest(keep_latest: int) -> set[str]:
    """mpq/ 下最新 keep_latest 个未发布调试批次的目录名。

    发布批次不占名额也不需要名额：它们由 ``_is_production_batch`` 独立保护，
    keep_latest 只决定留几份待验证的调试构建。
    """
    if keep_latest <= 0:
        return set()
    pending = [
        d
        for d in _batch_dirs(MPQ_DIR)
        if not is_batch_published(d, DIST_DIR) and not _is_production_batch(d)
    ]
    return {d.name for d in pending[-keep_latest:]}


def _archived_report_guard() -> dict[str, bool]:
    """归档批次的报告一律保留（供构建收尾的自动修剪用）。

    归档相关的删除只由 ``patch clean`` 按留存数执行。构建收尾修剪若把
    回滚保留批次的报告当「未发布批次」删掉，回滚点就失去校验依据。
    """
    return {d.name: True for d in _batch_dirs(DIST_SUPERSEDED_DIR)}


def _job_status(job_dir: Path) -> str | None:
    """直接读 job.json 的 status；文件缺失/损坏时返回 None。"""
    try:
        data = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return str(data.get("status") or "") or None


def _jobs_in_batches(batch_names: set[str]) -> set[str]:
    """mpq/ 下给定批次 manifest 声明的 job id 并集。"""
    jobs: set[str] = set()
    for name in batch_names:
        jobs |= patch_lineup.batch_job_ids(MPQ_DIR / name)
    return jobs


def _collect_batch_targets(
    parent: Path,
    older_than_cutoff: float | None,
    include_published: bool,
    protected: set[str],
    superseded: dict[str, bool] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """收集 mpq/ 或 reports/ 下的批次清理目标与跳过项。

    Args:
        parent: mpq/ 或 reports/。
        older_than_cutoff: 仅清理 mtime 早于该时刻的批次；None 不限。
        include_published: 是否包含已发布批次（发布批次 production 仍永不包含）。
        protected: 受保护的批次名（最新未发布批次）。
        superseded: 批次名 → 是否仍在回滚留存内；只对 reports/ 传入，
            让已归档批次的报告跟随归档留存（留存内跳过、超出则清理）。
    """
    targets: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    if not parent.exists():
        return targets, skipped

    for batch_dir in sorted(parent.iterdir()):
        if not batch_dir.is_dir():
            continue
        if not BATCH_DIR_PATTERN.match(batch_dir.name):
            skipped.append({"path": _display_path(batch_dir), "reason": "非批次目录"})
            continue
        if batch_dir.name in protected:
            skipped.append({"path": _display_path(batch_dir), "reason": PROTECTED_REASON})
            continue
        if superseded is not None and batch_dir.name in superseded:
            if superseded[batch_dir.name]:
                skipped.append({"path": _display_path(batch_dir), "reason": "回滚保留批次的报告"})
                continue
            if not _expired(batch_dir, older_than_cutoff):
                skipped.append({"path": _display_path(batch_dir), "reason": "未到期"})
                continue
            targets.append(_target(batch_dir, "已归档批次的报告"))
            continue
        if _is_production_batch(batch_dir):
            skipped.append({"path": _display_path(batch_dir), "reason": PRODUCTION_REASON})
            continue
        if not include_published and is_batch_published(batch_dir, DIST_DIR):
            skipped.append({"path": _display_path(batch_dir), "reason": "已发布批次"})
            continue
        if not _expired(batch_dir, older_than_cutoff):
            skipped.append({"path": _display_path(batch_dir), "reason": "未到期"})
            continue
        targets.append(_target(batch_dir, "未发布批次"))
    return targets, skipped


def _superseded_targets(
    retain: int,
    older_than_cutoff: float | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, bool]]:
    """dist-superseded 的清理目标：最新 retain 份跳过（回滚点），其余清理。

    Returns:
        (targets, skipped, 批次名 → 是否留存) —— 第三项交给 reports/ 侧
        让归档批次的报告跟随同一留存规则。
    """
    targets: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    retention: dict[str, bool] = {}
    for index, batch_dir in enumerate(_batch_dirs(DIST_SUPERSEDED_DIR, reverse=True)):
        kept = index < retain
        retention[batch_dir.name] = kept
        if kept:
            skipped.append({"path": _display_path(batch_dir), "reason": "回滚保留"})
            continue
        if not _expired(batch_dir, older_than_cutoff):
            skipped.append({"path": _display_path(batch_dir), "reason": "未到期"})
            continue
        targets.append(_target(batch_dir, f"超出留存数（保留最近 {retain} 份）"))
    return targets, skipped, retention


def _remove_targets(targets: list[dict[str, Any]]) -> list[dict[str, str]]:
    """逐目录删除并收集失败项；预览路径是项目根相对的，需还原为绝对路径。"""
    errors: list[dict[str, str]] = []
    for target in targets:
        src = Path(target["path"])
        if not src.is_absolute():
            src = settings.project_root / src
        try:
            shutil.rmtree(src)
        except OSError as e:
            errors.append({"path": target["path"], "error": str(e)})
    return errors


def _emit(log: Callable[[str], None] | None, message: str, *, level: int = logging.INFO) -> None:
    """修剪消息优先走调用方注入的构建日志，缺省落到模块 logger。"""
    if log is not None:
        log(message)
    else:
        logger.log(level, "%s", message)


def clean_workspace(
    execute: bool = False,
    older_than_days: int | None = None,
    include_published: bool = False,
    include_jobs: bool = False,
    keep_latest: int = 1,
) -> dict[str, Any]:
    """预览或清理工作区中间产物。

    Args:
        execute: False（默认）仅预览；True 执行删除。
        older_than_days: 仅清理目录 mtime 早于 N 天前的产物。
        include_published: 是否包含已发布批次（默认跳过；发布批次 production 永不包含）。
        include_jobs: 是否包含任务记录（默认不碰）；requested、发布阵容与所在
            调试批次本次仍保留的 generated 任务永不删除。
        keep_latest: 受保护的最新未发布批次数（mpq/ 与 reports/ 同步保护）。

    Returns:
        包含 dry_run / targets / skipped / total_size_bytes / errors 的字典。

    Raises:
        WorkspaceCleanerError: 构建任务运行中。
    """
    if get_build_status()["running"]:
        raise WorkspaceCleanerError("构建任务运行中，禁止清理工作区")

    cutoff: float | None = None
    if older_than_days is not None:
        cutoff = time.time() - older_than_days * 86400

    targets: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    # 受保护的最新未发布批次先算：任务记录的「在调」判据要引用它
    protected = _protected_latest(keep_latest)

    # 1) 任务记录：默认不在范围内；阵容任务是 `--release` 的输入，requested
    #    是排队中的构建，generated 只有在所在调试批次本次仍保留时才算在调——
    #    applied 只代表导入过测试服，不再承担「已上线」语义
    if include_jobs and PATCH_JOBS_DIR.exists():
        lineup_job_ids = patch_lineup.derive_lineup().job_ids
        debugging_job_ids = _jobs_in_batches(protected)
        for job_dir in sorted(PATCH_JOBS_DIR.iterdir()):
            if not job_dir.is_dir():
                continue
            if not JOB_ID_PATTERN.match(job_dir.name):
                skipped.append({"path": _display_path(job_dir), "reason": "非任务目录"})
                continue
            status = _job_status(job_dir)
            if status is None:
                skipped.append({"path": _display_path(job_dir), "reason": "任务状态不可读"})
                continue
            if status == "requested":
                skipped.append({"path": _display_path(job_dir), "reason": OPEN_JOB_REASON})
                continue
            if job_dir.name in lineup_job_ids:
                skipped.append({"path": _display_path(job_dir), "reason": LINEUP_JOB_REASON})
                continue
            if status == "generated" and job_dir.name in debugging_job_ids:
                skipped.append({"path": _display_path(job_dir), "reason": DEBUGGING_JOB_REASON})
                continue
            if not _expired(job_dir, cutoff):
                skipped.append({"path": _display_path(job_dir), "reason": "未到期"})
                continue
            targets.append(_target(job_dir, "任务记录"))

    # 2) 归档的旧正式版：按留存数清理，reports/ 侧跟随同一留存
    superseded_targets, superseded_skipped, retention = _superseded_targets(
        SUPERSEDED_RETAIN, cutoff
    )
    targets.extend(superseded_targets)
    skipped.extend(superseded_skipped)

    # 3) 批次产物与报告（最新未发布批次受保护，已发布批次默认跳过）
    for parent in (REPORTS_DIR, MPQ_DIR):
        batch_targets, batch_skipped = _collect_batch_targets(
            parent,
            cutoff,
            include_published,
            protected,
            superseded=retention if parent == REPORTS_DIR else None,
        )
        targets.extend(batch_targets)
        skipped.extend(batch_skipped)

    errors: list[dict[str, str]] = []
    if execute:
        errors = _remove_targets(targets)

    return {
        "dry_run": not execute,
        "targets": targets,
        "skipped": skipped,
        "total_size_bytes": sum(t["size_bytes"] for t in targets),
        "errors": errors,
    }


def prune_build_batches(
    keep_latest: int,
    current_batch: str,
    log: Callable[[str], None] | None = None,
) -> list[str]:
    """构建收尾时自动修剪：删除未被 keep_latest 保护的未发布批次与报告。

    与 :func:`clean_workspace` 的区别：不查构建状态（构建收尾时状态仍是
    running）、不碰任务记录与 dist-superseded（归档留存由 ``patch clean``
    执行），归档批次的报告同样不动。``current_batch`` 刚构建完，恒受保护。

    Returns:
        被清理的批次展示路径列表。
    """
    if keep_latest <= 0:
        return []
    protected = {current_batch} | _protected_latest(keep_latest)
    guard = _archived_report_guard()
    targets: list[dict[str, Any]] = []
    for parent in (REPORTS_DIR, MPQ_DIR):
        batch_targets, _ = _collect_batch_targets(
            parent,
            None,
            False,
            protected,
            superseded=guard if parent == REPORTS_DIR else None,
        )
        targets.extend(batch_targets)
    errors = _remove_targets(targets)
    for error in errors:
        _emit(log, f"自动修剪失败 {error['path']}：{error['error']}", level=logging.WARNING)
    failed = {error["path"] for error in errors}
    pruned = [t["path"] for t in targets if t["path"] not in failed]
    for path in pruned:
        _emit(log, f"已自动修剪旧构建批次：{path}")
    return pruned
