"""补丁产物审计报告读取服务。

构建时由 ``app.patches.audit_report.write_audit_report`` 写出批次级
audit-report.json（CLI/HTTP/AI 入口同源）；本模块提供按批次与按任务
两个加载入口。任务 job.json 经 ``app.patches.store`` 读取（builder 裸写 JSON，不经 Pydantic）。
"""

from __future__ import annotations

from typing import Any

from app.core import paths
from app.core.json_io import load_json
from app.core.path_display import project_abs
from app.patches.store import is_job_id, read_job_by_id


def load_audit_by_batch(batch: str) -> dict[str, Any]:
    """按批次时间戳加载审计报告。

    Raises:
        FileNotFoundError: 批次不存在或无审计报告。
    """
    if not paths.is_batch_name(batch):
        raise FileNotFoundError(f"批次 {batch} 无审计报告")
    report_path = paths.reports_dir() / batch / "audit-report.json"
    if not report_path.exists():
        raise FileNotFoundError(f"批次 {batch} 无审计报告")
    return load_json(report_path)


def load_audit_by_job(job_id: str) -> dict[str, Any]:
    """按任务 ID 加载其所属批次的审计切片。

    job.json 经 ``app.patches.store`` 读取（sql_files 等值为列表，不经 Pydantic 校验）。

    Raises:
        FileNotFoundError: 任务不存在 / 无审计路径 / 报告文件缺失。
    """
    if not is_job_id(job_id):
        raise FileNotFoundError(f"任务 {job_id} 不存在")
    manifest = read_job_by_id(job_id)
    if manifest is None:
        raise FileNotFoundError(f"任务 {job_id} 不存在")

    audit_rel = ((manifest.get("artifacts") or {}).get("output") or {}).get("audit")
    if not audit_rel:
        raise FileNotFoundError(f"任务 {job_id} 构建于审计功能上线前，无审计报告")
    report_path = project_abs(str(audit_rel))
    if not report_path.exists():
        raise FileNotFoundError(f"任务 {job_id} 的审计报告文件缺失: {audit_rel}")
    report = load_json(report_path)

    report_job_id = str(manifest.get("job_id") or job_id)
    job_meta: dict[str, Any] = next(
        (j for j in report.get("jobs", []) if j.get("job_id") == report_job_id),
        {},
    )
    sql_entries = [e for e in report.get("sql", []) if e.get("job_id") == report_job_id]
    return {
        "job_id": report_job_id,
        "resource_name": job_meta.get("resource_name") or manifest.get("resource_name") or job_id,
        "model_folder": job_meta.get("model_folder") or manifest.get("resource_model_folder"),
        "report": {
            "batch": report.get("batch"),
            "generated_at": report.get("generated_at"),
            "path": str(audit_rel),
        },
        "dbc": [e for e in report.get("dbc", []) if e.get("job_id") == report_job_id],
        "sql": sql_entries[0] if sql_entries else None,
        "mpq": report.get("mpq"),
    }
