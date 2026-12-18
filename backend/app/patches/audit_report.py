"""批次级审计报告的写出（构建期调用）。

``write_audit_report`` 由 ``app.patches.mount_builder`` 调用生成
audit-report.json（CLI/HTTP/AI 入口同源）；查阅侧读取入口在
``app.audit.patch``。
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core import paths
from app.core.json_io import save_json
from app.core.paths import MPQ_FILENAME
from app.patches.context import JobContext
from app.patches.store import load_batch_manifest


def _diff_against_previous(manifest: dict[str, Any], batch: str) -> dict[str, list[str]] | None:
    """与更早最近一个含 manifest.json 的 MPQ 批次做文件级 diff。

    按 path+sha256 对比，分为 added / replaced / unchanged；
    无更早批次清单时返回 None。
    """
    candidates = [
        d
        for d in paths.batch_dirs(paths.mpq_dir())
        if d.name < batch and (d / "manifest.json").exists()
    ]
    if not candidates:
        return None
    previous = load_batch_manifest(candidates[-1])
    previous_hashes = {f["path"]: f.get("sha256") for f in previous.files}
    added: list[str] = []
    replaced: list[str] = []
    unchanged: list[str] = []
    for entry in manifest.get("files", []):
        path = entry["path"]
        if path not in previous_hashes:
            added.append(path)
        elif previous_hashes[path] != entry.get("sha256"):
            replaced.append(path)
        else:
            unchanged.append(path)
    return {"added": added, "replaced": replaced, "unchanged": unchanged}


def write_audit_report(
    contexts: list[JobContext],
    dbc_records: list[dict[str, Any]],
    sql_entries: list[dict[str, Any]],
    manifest: dict[str, Any],
    batch: str,
    dry_run: bool = False,
) -> Path:
    """组装并写入批次级审计报告。

    Args:
        contexts: 本次构建的任务上下文。
        dbc_records: apply_dbc_operations 捕获的字段级变更记录。
        sql_entries: 每任务的 SQL 计划与落盘状态。
        manifest: build_mpq 生成的批次清单。
        batch: 批次时间戳（YYYYMMDD_HHMMSS）。
        dry_run: 为 True 时只返回路径，不落盘。

    Returns:
        审计报告路径。
    """
    report_path = paths.reports_dir() / batch / "audit-report.json"
    if dry_run:
        return report_path

    files = manifest.get("files", [])
    counts_by_kind = dict(Counter(str(f.get("kind", "asset")) for f in files))
    data = {
        "generated_at": datetime.now(UTC).isoformat(),
        "batch": batch,
        "job_ids": [ctx.job_id for ctx in contexts],
        "jobs": [
            {
                "job_id": ctx.job_id,
                "resource_name": ctx.resource.official_db.name or ctx.job_id,
                "model_folder": ctx.resource.model_folder,
            }
            for ctx in contexts
        ],
        "dbc": dbc_records,
        "sql": sql_entries,
        "mpq": {
            "batch": manifest.get("batch", batch),
            "path": manifest.get("mpq", MPQ_FILENAME),
            "obfuscation": manifest.get("obfuscation", "none"),
            "file_count": len(files),
            "counts_by_kind": counts_by_kind,
            "files": files,
            "diff": _diff_against_previous(manifest, batch),
        },
    }
    save_json(report_path, data)
    return report_path
