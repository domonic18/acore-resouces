"""补丁校验报告读取服务。

构建时由 ``app.patches.mount_builder`` 写出批次级 validation-report.json；
本服务提供按批次与按任务两个加载入口，供 HTTP 层暴露给界面。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core import paths
from app.core.json_io import load_json
from app.core.path_display import project_abs
from app.patches.store import find_batch_for_job, is_job_id, read_job_by_id
from app.schemas.patch import ValidationReportOut


def load_validation_report_by_batch(batch: str) -> ValidationReportOut:
    """按批次时间戳读取校验报告。

    Args:
        batch: MPQ 批次目录名，格式 YYYYMMDD_HHMMSS。

    Returns:
        整批次的校验报告。

    Raises:
        FileNotFoundError: 批次格式非法或报告不存在。
    """
    if not paths.is_batch_name(batch):
        raise FileNotFoundError(f"批次 {batch} 无校验报告")
    report_path = paths.reports_dir() / batch / "validation-report.json"
    if not report_path.exists():
        raise FileNotFoundError(f"批次 {batch} 无校验报告")
    return _to_report(load_json(report_path), batch=batch, path=report_path)


def load_validation_report_by_job(job_id: str) -> ValidationReportOut:
    """按任务 ID 读取其所属批次的校验报告切片。

    优先用任务自己登记的报告路径；登记丢失时（例如任务被重新创建过）
    回退到批次报告中该任务的记录。

    Args:
        job_id: 补丁任务 ID，形如 mount_0003。

    Returns:
        只含该任务的校验报告。

    Raises:
        FileNotFoundError: 任务不存在，或任何批次报告里都找不到该任务。
    """
    if not is_job_id(job_id):
        raise FileNotFoundError(f"任务 {job_id} 不存在")
    manifest = read_job_by_id(job_id)
    if manifest is None:
        raise FileNotFoundError(f"任务 {job_id} 不存在")

    output = (manifest.get("artifacts") or {}).get("output") or {}
    report_rel = output.get("validation_report")

    if report_rel:
        report_path = project_abs(str(report_rel))
        if report_path.exists():
            report = load_json(report_path)
            job_entry = next(
                (job for job in report.get("jobs", []) if job.get("job_id") == job_id),
                None,
            )
            if job_entry is not None:
                sliced = dict(report)
                sliced["jobs"] = [job_entry]
                sliced["batch_size"] = len(sliced.get("jobs") or [])
                return _to_report(sliced, batch=report_path.parent.name, path=report_path)
        # 登记的路径失效（报告被清理等），继续走批次回退
        raise FileNotFoundError(f"任务 {job_id} 登记的校验报告已不存在：{report_rel}")

    batch = find_batch_for_job(job_id)
    if batch is None:
        raise FileNotFoundError(
            f"任务 {job_id} 没有校验报告：任务未被构建过，或构建记录已被重新创建覆盖"
        )

    batch_report = load_validation_report_by_batch(batch)
    job_entry = next((job for job in batch_report.jobs if job.job_id == job_id), None)
    if job_entry is None:
        raise FileNotFoundError(f"批次 {batch} 的校验报告中无任务 {job_id}")
    return ValidationReportOut(
        batch=batch_report.batch,
        generated_at=batch_report.generated_at,
        batch_size=1,
        job_ids=[job_id],
        all_passed=job_entry.passed,
        path=batch_report.path,
        jobs=[job_entry],
    )


def _to_report(raw: dict[str, Any], *, batch: str, path: Path) -> ValidationReportOut:
    """把落盘的原始报告转换为响应模型。"""
    return ValidationReportOut(
        batch=batch,
        generated_at=raw.get("generated_at"),
        batch_size=int(raw.get("batch_size") or len(raw.get("jobs") or [])),
        job_ids=list(raw.get("job_ids") or []),
        all_passed=bool(raw.get("all_passed")),
        path=str(path),
        jobs=list(raw.get("jobs") or []),
    )
