"""补丁任务管理命令包。"""

from __future__ import annotations

from app.cli.patch import jobs as jobs
from app.cli.patch import lifecycle as lifecycle
from app.cli.patch import release as release
from app.cli.patch import workspace as workspace
from app.cli.patch._common import app as app

__all__ = ["app", "jobs", "lifecycle", "release", "workspace"]
