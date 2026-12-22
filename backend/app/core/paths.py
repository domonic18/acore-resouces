"""工作区路径与批次命名的单一来源。

补丁工作区（mpq / reports / dist / baseline）与发布区（wow-dbc 源目录、
SQL 模块目录）的路径此前在五六个服务里各写一份，且都在导入期按 settings
快照——测试得逐个模块 monkeypatch。这里全部改为**调用时**从 settings 读取：
服务经本模块取路径，测试只改 settings 就能把整个补丁工作区重定向到临时目录。
"""

from __future__ import annotations

import re
from pathlib import Path

from app.core.config import settings

# 批次目录名 = 构建时间戳 YYYYMMDD_HHMMSS
BATCH_NAME_PATTERN = re.compile(r"^\d{8}_\d{6}$")
# 构建产物（workspace/mpq/{批次}/）与正式补丁（publish 后的 dist 批次）的文件名
BUILD_PATCH_GLOB = "patch-*.mpq"
# 正式补丁文件名 patch-zhCN-{N}.mpq（客户端按 locale 目录 + 编号加载）
PUBLISHED_PATCH_PREFIX = "patch-zhCN-"
PUBLISHED_PATCH_GLOB = f"{PUBLISHED_PATCH_PREFIX}*.mpq"
# 构建产物 MPQ 文件名：manifest / readme / 批次清单 / 审计共用同一约定。
MPQ_FILENAME = "patch-mounts.mpq"


def mpqcli_path() -> Path:
    """wow-mpq-cli 二进制（list / read / extract / create 均经它）。"""
    return settings.project_root / "tools" / "wow-mpq-cli" / "build" / "bin" / "mpqcli"


def mpq_dir() -> Path:
    """构建产物根：workspace/mpq/{批次}/。"""
    return settings.mpq_output_dir


def reports_dir() -> Path:
    """批次报告根：workspace/reports/{批次}/。"""
    return settings.reports_dir


def dist_dir() -> Path:
    """分发根（玩家下载真相源）：workspace/dist/{批次}/。"""
    return settings.workspace_dir / "dist"


def dist_superseded_dir() -> Path:
    """发布同编号时归档的旧正式版（回滚点）：workspace/dist-superseded/。"""
    return settings.workspace_dir / "dist-superseded"


def trash_dir() -> Path:
    """资源目录页删除的回收站根：workspace/trash/{时间戳}/{原相对路径}/。"""
    return settings.workspace_dir / "trash"


def baseline_dir() -> Path:
    """正式补丁基线快照（publish 滚动写入）：workspace/baseline/。"""
    return settings.workspace_dir / "baseline"


def mpq_cache_dir() -> Path:
    """MPQ 查看器提取缓存：workspace/assets/mpq-cache/{hash}。"""
    return settings.workspace_dir / "assets" / "mpq-cache"


def is_batch_name(name: str) -> bool:
    """是否合法批次目录名（路径参数校验与目录发现共用同一规则）。"""
    return BATCH_NAME_PATTERN.match(name) is not None


def batch_dirs(parent: Path, *, reverse: bool = False) -> list[Path]:
    """Parent 下符合批次命名的子目录，按名字（= 构建时间戳）升序。"""
    if not parent.is_dir():
        return []
    found = [d for d in parent.iterdir() if d.is_dir() and is_batch_name(d.name)]
    return sorted(found, key=lambda d: d.name, reverse=reverse)


def batch_has_mpq(batch_dir: Path, pattern: str = BUILD_PATCH_GLOB) -> bool:
    """批次目录是否含匹配 ``pattern`` 的 MPQ。"""
    return any(batch_dir.glob(pattern))


def wow_dbc_dir() -> Path:
    """源 DBC 目录（wow-dbc 子模块工作区）。"""
    return settings.wow_dbc_dir


def sql_link_dir() -> Path:
    """指向 AzerothCore updates 目录的软链接。"""
    return settings.sql_updates_link_dir


def sql_mounts_dir() -> Path:
    """发布区坐骑模块 SQL 目录（updates 目录下的 mounts 子目录）。"""
    return settings.sql_mounts_dir
