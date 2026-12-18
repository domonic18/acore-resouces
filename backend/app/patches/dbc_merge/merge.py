"""DBC 字节层并集合并：客户端生效的表 ∪ 我们维护的表。

MPQ 的 DBC 是**整文件覆盖**：我们发布的表必须包含客户端当前生效的全部行，
否则补丁会让客户端「少掉」内容。2026-11-29 的远征补给包（物品 90007）图标
消失即此因——我们发布的 Item.dbc 少了发行方 patch-zhCN-5 里的 19 行。

合并规则（并集，我们优先）：

* 客户端有、我们没有的 ID → **补进来**（恢复发行方的行）；
* 两边都有但内容不同 → 保留我们的值，并把 ID 记入冲突清单供人工核对；
* 客户端行全部已在我们表里 → **原样拷贝我们的文件**（不重写，避免无谓的
  字符串块重排）；
* 写盘前按 ID 升序（客户端按 ID 列二分查找，乱序会查不到）；
* 退役行（``RetiredRows``）例外：这些行我们发布过、现已随坐骑退场，**不并回**、
  行保全守卫豁免；源表仍含退役行则报错（必须先删源行）。

比较在**原始字节层**完成（同一张表的字符串块由 wow-dbc-tool 规范化重建，
偏移一致，记录字节可直接逐字节比对；实现上只留每行 8 字节摘要，避免
Spell.dbc 那种 5 万行大表把整行留在内存里），因此不需要 schema；只有真正
要补行时才用 schema 化的 DBCFile 写入——表没有注册 schema 时直接报错，不
产出可能被写坏的文件。
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.patches.client_state import dbc_row_digests, dbc_shape
from app.patches.dbc_merge.errors import DbcMergeError
from app.patches.dbc_merge.retired import RetiredRows
from wow_dbc_tool import DBCFile
from wow_dbc_tool.core.exceptions import DBCError
from wow_dbc_tool.schema.registry import SchemaRegistry

logger = logging.getLogger(__name__)


@dataclass
class TableMergeResult:
    """单张表的合并结果。

    Attributes:
        table: 逻辑表名。
        client_source: 客户端生效副本的来源档案名；无客户端表时为 None。
        client_form: 客户端生效副本的存放形态（path / numeric）。
        client_copies: 参与合并的各副本（来源与行数）。
        client_rows: 客户端生效副本的行数。
        our_rows: 我们维护表的行数。
        merged_rows: 合并后写出的行数。
        restored_ids: 客户端有、我们没有 → 补回的 ID。
        conflict_ids: 同 ID 内容不同（保留我们的值）的 ID。
        retired_skipped: 档案里有、按退役行名单**没有**补回的 ID。
        missing_ids: 合并后仍然缺失的客户端行（必须为空）。
    """

    table: str
    client_source: str | None = None
    client_form: str | None = None
    client_copies: list[dict[str, Any]] = field(default_factory=list)
    client_rows: int = 0
    our_rows: int = 0
    merged_rows: int = 0
    restored_ids: list[int] = field(default_factory=list)
    conflict_ids: list[int] = field(default_factory=list)
    retired_skipped: list[int] = field(default_factory=list)
    missing_ids: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """可 JSON 序列化的摘要（写入 manifest / 报告）。"""
        return {
            "table": self.table,
            "client_source": self.client_source,
            "client_form": self.client_form,
            "client_copies": self.client_copies,
            "client_rows": self.client_rows,
            "our_rows": self.our_rows,
            "merged_rows": self.merged_rows,
            "restored_count": len(self.restored_ids),
            "restored_ids": self.restored_ids[:200],
            "conflict_count": len(self.conflict_ids),
            "conflict_ids": self.conflict_ids[:200],
            "retired_skipped": self.retired_skipped[:200],
            "missing_ids": self.missing_ids[:200],
        }


@dataclass(frozen=True)
class _Rows:
    """表的行摘要：结构 + ID 集合 + 每行摘要。

    Attributes:
        shape: (字段数, 记录长度)。
        ids: 全部记录的 ID。
        digests: ID → 行内容摘要（8 字节）。
    """

    shape: tuple[int, int]
    ids: frozenset[int]
    digests: dict[int, bytes]


def _read_rows(path: Path, table: str) -> _Rows:
    """读取表的行摘要；无法解析时报错。"""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise DbcMergeError(f"无法读取表 {table}：{exc}") from exc
    shape = dbc_shape(data)
    if shape is None:
        raise DbcMergeError(f"表 {table} 不是有效的 WDBC 文件：{path}")
    _, field_count, record_size = shape
    digests = dbc_row_digests(data)
    return _Rows(shape=(field_count, record_size), ids=frozenset(digests), digests=digests)


def sort_records_by_id(dbc: DBCFile) -> None:
    """按 ID 升序排列记录（稳定排序），写出 DBC 前的最后一道工序。

    WoW 客户端按 ID 列二分查找 DBC 行。新增记录若追加在文件末尾，会破坏
    ID 升序——官方 DBC 全部按 ID 升序存放，我们追加的行落在升序区间之外，
    客户端二分查找会查不到自定义行：坐骑的 CreatureDisplayInfo /
    CreatureModelData 解析为空，客户端随即加载无效模型而崩溃。
    schema 无 ID 列（如无索引列的辅助表）或 ID 非整数时保持原顺序。

    Args:
        dbc: 待写出的 DBC 文件对象（就地排序其记录列表）。
    """
    try:
        dbc.records.sort(key=lambda record: int(record.get("ID")))
    except (DBCError, KeyError, TypeError, ValueError):
        return


@dataclass(frozen=True)
class ClientCopies:
    """参与合并的客户端表副本及报告用元信息。

    Attributes:
        paths: 客户端各档案里这张表的副本路径（可多份，取并集，生效份在最前）。
        source: 客户端生效副本的来源档案名（写入结果，供报告）。
        form: 客户端生效副本的存放形态（写入结果）。
        details: 各副本的来源与行数（写入结果，供报告）。
    """

    paths: Sequence[Path] = ()
    source: str | None = None
    form: str | None = None
    details: Sequence[dict[str, Any]] = ()


def merge_table(
    table: str,
    our_path: Path,
    out_path: Path,
    client: ClientCopies | None = None,
    *,
    retired: RetiredRows | None = None,
) -> TableMergeResult:
    """把客户端各副本的表并入我们维护的表，写出合并结果。

    Args:
        table: 逻辑表名（如 ``Item.dbc``）。
        our_path: 我们维护的源表路径。
        out_path: 合并结果写出路径。
        client: 客户端副本及报告元信息；None 表示客户端没有该表。
        retired: 退役行集合；缺省只读名单文件（发布构建需并入 ``retired_auto``）。

    Returns:
        合并结果摘要。

    Raises:
        DbcMergeError: 源表仍含退役行、表无法装载、缺 schema 无法补行或写出失败。
    """
    ours = _read_rows(our_path, table)
    table_retired = (retired if retired is not None else RetiredRows.load()).for_table(table)
    stale = sorted(table_retired & ours.ids)
    if stale:
        raise DbcMergeError(
            f"表 {table} 源文件仍含退役行 {stale[:10]}（名单 {settings.dbc_retired_file.name}）："
            "退役行必须先从 data/wow-dbc 源表删除再构建"
        )
    result = TableMergeResult(
        table=table,
        client_source=client.source if client else None,
        client_form=client.form if client else None,
        our_rows=len(ours.ids),
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    copies = list(client.paths) if client else []
    if client and client.details:
        result.client_copies = list(client.details)

    if not copies:
        shutil.copy2(our_path, out_path)
        result.merged_rows = result.our_rows
        return result

    theirs = [_read_rows(path, table) for path in copies]
    # 生效的那份（copies[0]）字段布局必须与我们一致——不一致说明这张表在
    # 客户端是另一个版本，我们发布的表会顶掉它的结构，必须报错。
    if theirs[0].shape != ours.shape:
        raise DbcMergeError(
            f"表 {table} 字段布局不一致：我们 {ours.shape}，客户端 {theirs[0].shape}（无法合并）"
        )
    mergeable = _mergeable_copies(copies, theirs, ours, table)
    missing = _collect_client_rows(result, ours, theirs[0], table_retired, mergeable)

    if not missing:
        # 客户端的行我们全都有 → 原样保留我们的文件，不重写字符串块。
        shutil.copy2(our_path, out_path)
        result.merged_rows = result.our_rows
        return result

    # 空壳 schema（字段表为空）同样不能用：写出去的行没有字段，客户端读不到。
    if not SchemaRegistry.get(table):
        raise DbcMergeError(
            f"表 {table} 客户端新增 {len(missing)} 行，但该表没有可用的字段定义"
            f"（schema 未注册或为空壳），无法安全补行"
            f"（前 10 条：{missing[:10]}）；请先补全 schema 再发布"
        )

    our_dbc = _load_dbc(our_path, table)
    _restore_missing_rows(our_dbc, mergeable, missing, table_retired, result)
    sort_records_by_id(our_dbc)
    try:
        our_dbc.save(out_path)
    except (DBCError, OSError) as exc:
        raise DbcMergeError(f"写出合并表 {table} 失败：{exc}") from exc
    result.merged_rows = len(our_dbc.records)
    result.restored_ids.sort()
    return result


def _mergeable_copies(
    copies: Sequence[Path],
    theirs: Sequence[_Rows],
    ours: _Rows,
    table: str,
) -> list[tuple[Path, _Rows]]:
    """过滤掉字段布局不同的旧副本。

    被盖住的旧副本可能是更老的表结构（字段数不同），并进来会写坏表；
    跳过即可——它们本来就轮不到生效。
    """
    mergeable: list[tuple[Path, _Rows]] = []
    for path, rows in zip(copies, theirs, strict=True):
        if rows.shape != ours.shape:
            logger.warning(
                "跳过字段布局不同的客户端副本：%s（%s，客户端 %s）",
                path,
                table,
                rows.shape,
            )
            continue
        mergeable.append((path, rows))
    return mergeable


def _collect_client_rows(
    result: TableMergeResult,
    ours: _Rows,
    effective: _Rows,
    table_retired: frozenset[int],
    mergeable: Sequence[tuple[Path, _Rows]],
) -> list[int]:
    """登记退役跳过/冲突/行数，返回需要补回的客户端 ID（升序）。

    冲突只跟**生效的那份**比：被盖住的旧副本是更老的值，拿它们比会得到
    一大堆「冲突」，但那些行本来就轮不到生效，比了也没意义。
    """
    client_ids: set[int] = set()
    for _path, rows in mergeable:
        client_ids |= rows.ids
    # 退役行：我们发布过、现已退场，档案里有也不并回（源表残留已在入口报错）。
    result.retired_skipped = sorted(table_retired & client_ids)
    client_ids -= table_retired
    conflicts = {
        rid for rid in ours.ids & effective.ids if ours.digests[rid] != effective.digests[rid]
    }
    result.client_rows = len(effective.ids)
    result.conflict_ids = sorted(conflicts)
    return sorted(client_ids - ours.ids)


def _load_dbc(path: Path, table: str) -> DBCFile:
    """装载 schema 化的 DBC 文件；失败转领域错误。"""
    try:
        return DBCFile(path).load()
    except (DBCError, OSError) as exc:
        raise DbcMergeError(f"无法装载表 {table}：{exc}") from exc


def _restore_missing_rows(
    our_dbc: DBCFile,
    mergeable: Sequence[tuple[Path, _Rows]],
    missing: Sequence[int],
    table_retired: frozenset[int],
    result: TableMergeResult,
) -> None:
    """把客户端副本里我们缺的行补进 our_dbc，并把补回的 ID 记入结果。"""
    our_ids = {int(record.get("ID")) for record in our_dbc.records if record.get("ID")}
    missing_set = set(missing)
    for path, rows in mergeable:
        if not (rows.ids & missing_set):
            continue
        their_dbc = _load_dbc(path, result.table)
        for record in their_dbc.records:
            rid = record.get("ID")
            if rid is None:
                continue
            rid = int(rid)
            if rid in our_ids or rid in table_retired:
                continue
            our_dbc.add(**record.to_dict())
            our_ids.add(rid)
            result.restored_ids.append(rid)


def verify_row_preservation(
    merged_path: Path,
    client_path: Path,
    *,
    table: str | None = None,
    retired: RetiredRows | None = None,
) -> list[int]:
    """校验合并结果是否覆盖客户端全部行。

    Args:
        merged_path: 合并后的表路径。
        client_path: 客户端生效的表路径。
        table: 逻辑表名；给出时退役行名单内的 ID 不算缺失。
        retired: 退役行集合；缺省只读名单文件。

    Returns:
        合并结果里缺失的客户端行 ID（空列表表示通过）。
    """
    merged = _read_rows(merged_path, "合并结果")
    client = _read_rows(client_path, "客户端")
    missing = client.ids - merged.ids
    if table is not None:
        missing -= (retired if retired is not None else RetiredRows.load()).for_table(table)
    return sorted(missing)
