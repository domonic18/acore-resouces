"""DBC 退役行名单：我们发布过、现已退场的行不并回。

名单文件 ``data/dbc-retired.yaml`` ∪ 调用方传入的发布修剪集合；显式构造、
显式传参，不设进程级状态。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

from app.core.config import settings
from app.patches.dbc_merge.errors import DbcMergeError


def load_retired_ids(path: Path | None = None) -> dict[str, frozenset[int]]:
    """读取退役行名单（我们发布过、现已退场的行）。

    Args:
        path: 名单文件路径；缺省取 ``settings.dbc_retired_file``。

    Returns:
        表名（小写）→ 退役行 ID 集合；名单文件不存在时为空映射。

    Raises:
        DbcMergeError: 名单无法读取或格式不合法（顶层须为 表名 → 整数 ID 列表）。
    """
    path = path or settings.dbc_retired_file
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise DbcMergeError(f"无法读取退役行名单 {path}：{exc}") from exc
    if not isinstance(data, dict):
        raise DbcMergeError(f"退役行名单 {path} 格式错误：顶层必须是 表名 → ID 列表 的映射")
    retired: dict[str, frozenset[int]] = {}
    for table, ids in data.items():
        try:
            retired[str(table).lower()] = frozenset(int(item) for item in (ids or []))
        except (TypeError, ValueError) as exc:
            raise DbcMergeError(
                f"退役行名单 {path} 表 {table} 的 ID 必须是整数列表：{exc}"
            ) from exc
    return retired


@dataclass(frozen=True)
class RetiredRows:
    """退役行集合：名单文件 ∪ 自动推导（发布修剪），表名大小写不敏感。

    显式构造、显式传参，不设进程级状态：发布构建与 publish 行保全校验各自
    持有自己的集合，不会互相污染，也不依赖「必须在某个 with 作用域内调用」
    的隐式时序。
    """

    by_table: Mapping[str, frozenset[int]]

    def for_table(self, table: str) -> frozenset[int]:
        """某张表的退役行 ID；未登记的表为空集。"""
        return self.by_table.get(table.lower(), frozenset())

    @classmethod
    def load(
        cls,
        auto: Mapping[str, Sequence[int]] | None = None,
        path: Path | None = None,
    ) -> RetiredRows:
        """名单文件（缺省 ``settings.dbc_retired_file``）∪ 自动退役集合。

        名单很小，每次调用重读、不缓存——改名单无需重启进程。
        """
        merged: dict[str, set[int]] = {
            table: set(ids) for table, ids in load_retired_ids(path).items()
        }
        for table, ids in (auto or {}).items():
            merged.setdefault(str(table).lower(), set()).update(int(item) for item in ids or [])
        return cls(by_table={table: frozenset(ids) for table, ids in merged.items()})
