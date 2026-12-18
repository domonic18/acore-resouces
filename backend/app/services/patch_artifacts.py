"""补丁产物清单服务。

把 job.json 里记录的产物路径整理成带可下载链接的清单，
供界面展示「产物在哪、能不能点开」。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.schemas.patch import ArtifactEntry, JobArtifactsOut
from app.services import patch_paths, patch_store
from app.services.patch_batches import list_patch_batches
from app.services.patch_reports import find_batch_for_job
from app.services.path_display import project_abs, project_rel

# 批次目录内随包分发的说明文件
BATCH_META_FILES: tuple[tuple[str, str], ...] = (
    ("manifest.json", "批次清单"),
    ("changelog.md", "变更日志"),
    ("readme.txt", "说明文件"),
)


def load_job_artifacts(job_id: str) -> JobArtifactsOut:
    """组装补丁任务的产物清单。

    Args:
        job_id: 补丁任务 ID。

    Returns:
        产物条目列表，每项含路径、是否存在与可下载 URL。

    Raises:
        FileNotFoundError: 任务不存在。
    """
    if not patch_store.is_job_id(job_id):
        raise FileNotFoundError(f"任务 {job_id} 不存在")
    manifest = patch_store.read_job_by_id(job_id)
    if manifest is None:
        raise FileNotFoundError(f"任务 {job_id} 不存在")

    output = (manifest.get("artifacts") or {}).get("output") or {}
    resource_id = manifest.get("resource_id")

    # 任务被重新创建过时产物登记会丢失（artifacts 为空），
    # 这时回退到批次级的产物清单——产物本身还在磁盘上。
    if not output:
        output = _batch_output_for_job(job_id)

    batch = _batch_of(output.get("mpq"))
    entries = _sql_entries(output.get("sql_files") or [], resource_id)
    entries.extend(_mpq_entries(output.get("mpq")))
    entries.extend(_report_entries(output))
    if batch:
        for name, label in BATCH_META_FILES:
            candidate = patch_paths.mpq_dir() / batch / name
            entries.append(_file_entry("batch_meta", label, project_rel(candidate)))

    return JobArtifactsOut(job_id=job_id, batch=batch, entries=entries)


def _sql_entries(sql_files: list[Any], resource_id: Any) -> list[ArtifactEntry]:
    """job.json 的 sql_files 是批次级列表，这里只取属于本任务的那些。

    SQL 目录名以资源 ID 前缀命名，如 mounts/0004_CoreHound2/。
    """
    entries: list[ArtifactEntry] = []
    for sql_file in sql_files:
        path = str(sql_file)
        if isinstance(resource_id, int) and f"/{resource_id:04d}_" not in path:
            continue
        entries.append(_file_entry("sql", "SQL 补丁", path))
    return entries


def _mpq_entries(mpq_path: Any) -> list[ArtifactEntry]:
    """客户端补丁包及其已发布副本（发布后构建侧目录会被清理）。"""
    if not mpq_path:
        return []
    entries = [_file_entry("mpq", "客户端补丁包", str(mpq_path))]
    batch = _batch_of(mpq_path)
    dist_mpq = _published_mpq(batch) if batch else None
    if dist_mpq is not None:
        entries.append(_file_entry("mpq_published", "已发布补丁包", dist_mpq))
    return entries


def _report_entries(output: dict[str, Any]) -> list[ArtifactEntry]:
    """校验报告、审计报告与 DBC 源目录。"""
    entries: list[ArtifactEntry] = []
    validation_report = output.get("validation_report")
    if validation_report:
        entries.append(_file_entry("validation_report", "校验报告", str(validation_report)))

    audit = output.get("audit")
    if audit:
        entries.append(_file_entry("audit", "审计报告", str(audit)))

    dbc_dir = output.get("dbc_dir")
    if dbc_dir:
        entries.append(
            ArtifactEntry(
                kind="dbc_dir",
                label="DBC 源目录",
                path=str(dbc_dir),
                url=None,
                exists=project_abs(str(dbc_dir)).exists(),
                is_dir=True,
            )
        )
    return entries


def _batch_output_for_job(job_id: str) -> dict[str, Any]:
    """取任务所属批次的产物清单（任务自身登记丢失时的回退）。"""
    batch = find_batch_for_job(job_id)
    if batch is None:
        return {}
    for item in list_patch_batches():
        if item.batch_id == batch:
            return dict(item.output)
    return {}


def _file_entry(kind: str, label: str, path: str) -> ArtifactEntry:
    """构造单个产物条目。"""
    absolute = project_abs(path)
    exists = absolute.exists()
    return ArtifactEntry(
        kind=kind,
        label=label,
        path=path,
        url=_download_url(path) if exists and absolute.is_file() else None,
        exists=exists,
        is_dir=absolute.is_dir(),
        size_bytes=absolute.stat().st_size if exists and absolute.is_file() else None,
    )


def _download_url(relative_path: str) -> str:
    """生成预览/下载用的 API 路径。

    复用 /api/preview/file/ 端点——它已做 project_root 内的路径穿越防护。
    """
    return "/api/preview/file/" + relative_path.lstrip("/")


def _batch_of(mpq_path: Any) -> str | None:
    """从 MPQ 路径推断批次目录名。"""
    if not mpq_path:
        return None
    name = Path(str(mpq_path)).parent.name
    return name if patch_paths.is_batch_name(name) else None


def _published_mpq(batch: str) -> str | None:
    """查找该批次已发布的补丁包（发布后构建侧目录会被清理）。"""
    dist_dir = patch_paths.dist_dir() / batch
    if not dist_dir.exists():
        return None
    for mpq in sorted(dist_dir.glob(patch_paths.PUBLISHED_PATCH_GLOB)):
        return project_rel(mpq)
    return None
