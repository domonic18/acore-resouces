"""系统信息 API 响应模型（/health、/api/system/info）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthOut(BaseModel):
    """存活探针响应：`app` 标识后端身份，桌面端据此拒绝任意占用端口的进程。"""

    status: Literal["ok"]
    app: Literal["acore-resouces"] = "acore-resouces"


class SystemPaths(BaseModel):
    """settings 解析出的关键路径（本机绝对路径字符串）。"""

    project_root: str
    data_dir: str
    resources_dir: str
    sources_dir: str
    workspace_dir: str
    patch_jobs_dir: str
    acore_sql_updates_dir: str | None
    logs_dir: str
    db_file: str


class SystemHealth(BaseModel):
    """registry 与 SQLite 缓存是否就位。"""

    registry_exists: bool
    db_exists: bool


class SystemInfoOut(BaseModel):
    """路径配置、资源统计与健康状态。"""

    paths: SystemPaths
    counts: dict[str, int]
    health: SystemHealth
