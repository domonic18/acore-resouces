"""补丁构建的路径与文件名常量。

全部路径在**调用时**从 app.core.config.settings 读取（测试只改 settings
即可重定向目录）。工作区目录（mpq/ reports/ dist/ 等）与 mpqcli 路径统一走
``app.services.patch_paths`` 的函数，不在这里重复。
"""

from __future__ import annotations

from pathlib import Path

from app.core.config import settings


def wow_dbc_dir() -> Path:
    """源 DBC 目录（wow-dbc 子模块工作区）。"""
    return settings.wow_dbc_dir


def sql_link_dir() -> Path:
    """指向 AzerothCore updates 目录的软链接。"""
    return settings.sql_updates_link_dir


def sql_mounts_dir() -> Path:
    """发布区坐骑模块 SQL 目录（updates 目录下的 mounts 子目录）。"""
    return settings.sql_mounts_dir
