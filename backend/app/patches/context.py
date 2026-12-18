"""补丁任务的运行时上下文模型（低层共享）。

JobContext 被 mount_patch_builder 各子模块与 patch_audit 共享；独立成模块
后这些服务无需导入整个 mount_patch_builder 包。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.schemas.patch import DBCPlan, SQLPlan
from app.schemas.resource import Resource


@dataclass
class JobContext:
    """单个补丁任务的运行时上下文。

    资源与计划均在构建开始时从真相源现场读取/生成，
    任务目录中不落盘任何快照（dry-run 计划除外）。
    """

    job_dir: Path
    job_id: str
    manifest: dict[str, Any]
    resource: Resource
    dbc_plan: DBCPlan
    sql_plan: SQLPlan
    assets: dict[str, Any]
