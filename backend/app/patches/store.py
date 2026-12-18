"""补丁任务（job.json）与批次清单（manifest.json）的读写收口。

这两个文件由 builder / 外部脚本裸写、不经 Pydantic，历史数据里有枚举外
状态（如 cancelled）与顶层不是对象的损坏文件。读取统一从这里走：

- 宽容读（``read_job`` / ``load_batch_manifest``）：缺失或损坏返回 None /
  空清单，供列表、巡检、清理等「读不到就按没有处理」的调用方；
- 严格读（``load_job`` / ``load_batch_manifest(strict=True)``）：抛
  ``PatchStoreError`` 并区分缺失与损坏，供构建、回写等不能吞掉问题的调用方。

状态归一化只有 ``normalize_job_status`` 一处；写出经 ``app.core.json_io``
（保留未知字段、统一 ``ensure_ascii=False, indent=2``）。本模块只依赖 core 与
schemas，不引用任何服务模块（它是补丁服务层的最底层）。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from app.core import paths
from app.core.config import settings
from app.core.json_io import load_json, save_json
from app.schemas.patch import BatchMode, PatchJobStatus

# 与 app.patches.exporter.jobs._build_job_id 的产出一致：{resource_type}_{id:04d}
JOB_ID_PATTERN = re.compile(r"^[a-z]+_\d{4}$")
JOB_STATUSES: frozenset[str] = frozenset({"requested", "generated", "applied", "failed"})
JOB_JSON = "job.json"
MANIFEST_JSON = "manifest.json"


class PatchStoreError(Exception):
    """job.json / manifest.json 读取失败；``missing`` 区分文件缺失与内容损坏。"""

    def __init__(self, path: Path, message: str, *, missing: bool) -> None:
        super().__init__(message)
        self.path = path
        self.missing = missing


def _read_dict(path: Path) -> dict[str, Any]:
    try:
        data = load_json(path)
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise PatchStoreError(path, f"文件缺失：{path}", missing=True) from exc
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise PatchStoreError(path, f"文件损坏：{path}（{exc}）", missing=False) from exc
    if not isinstance(data, dict):
        raise PatchStoreError(path, f"文件损坏：{path}（顶层不是 JSON 对象）", missing=False)
    return data


# ----------------------------------------------------------------- job.json


def is_job_id(value: str) -> bool:
    """是否为合法任务 ID（``{resource_type}_{id:04d}``，兼作路径穿越防线）。"""
    return bool(JOB_ID_PATTERN.match(value))


def job_dir_for(job_id: str) -> Path:
    """任务目录 ``workspace/patch-jobs/{job_id}``（调用时读 settings）。"""
    return settings.patch_jobs_dir / job_id


def normalize_job_status(raw: Any) -> PatchJobStatus:
    """状态归一化：缺失 → requested；枚举外（cancelled 等）→ failed。

    直接透传会让 Pydantic 校验失败、列表接口 500，或让非法状态漏进前端。
    """
    status = str(raw or "requested")
    return cast(PatchJobStatus, status) if status in JOB_STATUSES else "failed"


def load_job(job_dir: Path) -> dict[str, Any]:
    """严格读任务目录下的 job.json。

    Raises:
        PatchStoreError: 文件缺失或损坏。
    """
    return _read_dict(job_dir / JOB_JSON)


def read_job(job_dir: Path) -> dict[str, Any] | None:
    """宽容读 job.json：缺失或损坏返回 None。"""
    try:
        return load_job(job_dir)
    except PatchStoreError:
        return None


def read_job_by_id(job_id: str) -> dict[str, Any] | None:
    """按任务 ID 宽容读 job.json；调用方需先用 ``is_job_id`` 校验外部输入。"""
    return read_job(job_dir_for(job_id))


def write_job(job_dir: Path, data: dict[str, Any]) -> None:
    """写出 job.json（整文件覆盖，调用方负责保留要留的字段）。"""
    save_json(job_dir / JOB_JSON, data)


# ------------------------------------------------------------ manifest.json


@dataclass(frozen=True)
class BatchManifest:
    """批次目录下 manifest.json 的视图；``save()`` 原样写回（保留未知字段）。

    类型化属性对缺失/非法值返回 None，消费方不必各自再判一次；
    ``data`` / ``get`` 透传尚未类型化的字段。
    """

    data: dict[str, Any]
    path: Path

    @property
    def empty(self) -> bool:
        """是否为空清单（文件缺失、损坏，或确实是空对象）。"""
        return not self.data

    def get(self, key: str, default: Any = None) -> Any:
        """读 manifest 原始字段。"""
        return self.data.get(key, default)

    def save(self) -> None:
        """把 manifest 写回磁盘。"""
        save_json(self.path, self.data)

    @property
    def jobs(self) -> list[str]:
        """声明的 job id（去重、保持文件顺序）；条目为字符串或含 job_id 的字典。"""
        jobs: list[str] = []
        for job in self.data.get("jobs") or []:
            if isinstance(job, str) and job and job not in jobs:
                jobs.append(job)
            elif isinstance(job, dict) and job.get("job_id"):
                job_id = str(job["job_id"])
                if job_id not in jobs:
                    jobs.append(job_id)
        return jobs

    @property
    def job_ids(self) -> frozenset[str]:
        """声明的 job id 集合。"""
        return frozenset(self.jobs)

    @property
    def files(self) -> list[dict[str, Any]]:
        """Manifest 登记的文件条目（只保留字典形态）。"""
        return [entry for entry in self.data.get("files") or [] if isinstance(entry, dict)]

    @property
    def mode(self) -> BatchMode | None:
        """批次身份；分层上线前的历史批次无 mode → None（按 staging 对待）。"""
        mode = self.data.get("mode")
        return cast(BatchMode, mode) if mode in ("staging", "production") else None

    @property
    def obfuscation(self) -> str | None:
        """混淆等级（none / basic）；缺失或非法值 → None（按未混淆对待）。"""
        level = self.data.get("obfuscation")
        return cast(str, level) if level in ("none", "basic") else None

    @property
    def generated_at(self) -> str | None:
        """构建时间（manifest 原样字符串）。"""
        value = self.data.get("generated_at")
        return str(value) if value else None

    @property
    def patch_number(self) -> int | None:
        """发布时回写的补丁编号；未发布（或值非法）→ None。"""
        value = self.data.get("patch_number")
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    @property
    def patch_file(self) -> str | None:
        """发布时回写的 MPQ 文件名（如 patch-zhCN-6.mpq）；未发布 → None。"""
        value = self.data.get("patch_file")
        return value if isinstance(value, str) and value else None

    @property
    def retired_auto(self) -> dict[str, list[int]] | None:
        """``--release`` 修剪掉的非阵容行（表 → ID 列表）；未登记 → None。"""
        retired = self.data.get("retired_auto")
        if not isinstance(retired, dict):
            return None
        return {
            str(table): [int(item) for item in ids]
            for table, ids in retired.items()
            if isinstance(ids, list)
        }


def load_batch_manifest(batch_dir: Path, *, strict: bool = False) -> BatchManifest:
    """读批次目录（mpq/、dist/、dist-superseded/ 下任一处）的 manifest.json。

    Args:
        batch_dir: 批次目录。
        strict: True 时缺失/损坏抛 ``PatchStoreError``——回写前用，防止把
            损坏的清单当空对象整体覆盖；缺省宽容返回空清单。

    Raises:
        PatchStoreError: ``strict`` 且文件缺失或损坏。
    """
    path = batch_dir / MANIFEST_JSON
    if not strict:
        try:
            return BatchManifest(data=_read_dict(path), path=path)
        except PatchStoreError:
            return BatchManifest(data={}, path=path)
    return BatchManifest(data=_read_dict(path), path=path)


# ------------------------------------------------------ 任务 → 批次索引


@dataclass
class _BatchIndexCache:
    """「任务 ID → 批次号」索引的进程级缓存，按 reports 目录路径与 mtime 失效。"""

    stamp: tuple[str, float] | None = None
    index: dict[str, str] | None = None


_batch_index = _BatchIndexCache()


def find_batch_for_job(job_id: str) -> str | None:
    """找出包含指定任务的批次号。

    任务的 job.json 里登记了产物路径，正常情况下直接查得到报告；
    但任务被重新创建过（旧实现会清空 artifacts）时登记就丢了——
    这时从批次报告里反查，报告本身仍然覆盖该任务。

    Args:
        job_id: 补丁任务 ID。

    Returns:
        批次号；找不到时返回 None。
    """
    return _job_batch_index().get(job_id)


def _job_batch_index() -> dict[str, str]:
    """构建「任务 ID → 批次号」索引（按 reports 目录路径与 mtime 缓存）。"""
    reports_dir = paths.reports_dir()
    if not reports_dir.exists():
        return {}

    stamp = (str(reports_dir), reports_dir.stat().st_mtime)
    if _batch_index.index is not None and _batch_index.stamp == stamp:
        return _batch_index.index

    index: dict[str, str] = {}
    for batch_dir in sorted(reports_dir.iterdir()):
        if not batch_dir.is_dir():
            continue
        report_path = batch_dir / "validation-report.json"
        if not report_path.exists():
            continue
        try:
            report = load_json(report_path)
        except (json.JSONDecodeError, OSError):
            continue
        for job in report.get("jobs", []) or []:
            job_id = job.get("job_id")
            if job_id:
                # 按目录名升序遍历，后者更新——保留最新批次
                index[str(job_id)] = batch_dir.name

    _batch_index.index = index
    _batch_index.stamp = stamp
    return index
