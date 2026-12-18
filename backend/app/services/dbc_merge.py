"""DBC 合并：客户端生效的表 ∪ 我们维护的表。

MPQ 的 DBC 是**整文件覆盖**：我们发布的表必须包含客户端当前生效的全部行，
否则补丁会让客户端「少掉」内容。2026-11-29 的远征补给包（物品 90007）图标
消失即此因——我们发布的 Item.dbc 少了发行方 patch-zhCN-5 里的 19 行。

合并规则（并集，我们优先）：

* 客户端有、我们没有的 ID → **补进来**（恢复发行方的行）；
* 两边都有但内容不同 → 保留我们的值，并把 ID 记入冲突清单供人工核对；
* 客户端行全部已在我们表里 → **原样拷贝我们的文件**（不重写，避免无谓的
  字符串块重排）；
* 写盘前按 ID 升序（客户端按 ID 列二分查找，乱序会查不到）；
* 退役行名单（``data/dbc-retired.yaml``）里的 ID 例外：这些行我们发布过、现已随
  坐骑退场，**不并回**、行保全守卫豁免；源表仍含退役行则报错（必须先删源行）。

比较在**原始字节层**完成（同一张表的字符串块由 wow-dbc-tool 规范化重建，
偏移一致，记录字节可直接逐字节比对；实现上只留每行 8 字节摘要，避免
Spell.dbc 那种 5 万行大表把整行留在内存里），因此不需要 schema；只有真正
要补行时才用 schema 化的 DBCFile 写入——表没有注册 schema 时直接报错，不
产出可能被写坏的文件。

合并只作用于 MPQ staging 目录，**不修改 data/wow-dbc 子模块**——子模块保持
「我们维护的行」语义，评审与 PR 不受影响。
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from wow_dbc_tool import DBCFile
from wow_dbc_tool.core.exceptions import DBCError
from wow_dbc_tool.schema.registry import SchemaRegistry

from app.core.config import settings
from app.services.client_state import (
    ClientState,
    ResolvedFile,
    dbc_ids,
    dbc_row_digests,
    dbc_shape,
    mpq_listing,
    mpq_read,
)

logger = logging.getLogger(__name__)

DBFilesClient_PREFIX = "dbfilesclient\\"


class DbcMergeError(RuntimeError):
    """DBC 合并失败（表无法装载 / 缺 schema 无法补行 / 合并后仍缺客户端行）。"""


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


def _sort_records_by_id(dbc: DBCFile) -> None:
    """按 ID 升序排列记录（客户端按 ID 二分查找，追加行落在升序区间外会查不到）。"""
    try:
        dbc.records.sort(key=lambda record: int(record.get("ID")))
    except (DBCError, KeyError, TypeError, ValueError):
        return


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


def retired_ids(table: str) -> frozenset[int]:
    """表的退役行 ID = 名单文件 ∪ 自动推导（发布修剪）。

    名单很小，每次读取、不缓存——改名单无需重启进程。
    """
    key = table.lower()
    return load_retired_ids().get(key, frozenset()) | _auto_retired.get(key, frozenset())


# 发布构建（patch build --release）修剪非阵容行时注入：{表名: 将删 ID}。
# 退役集合 = 文件 ∪ 自动，只在 retired_ids 这一处合并；构建合并与发布行保全校验
# 都在 auto_retired_scope 内执行，否则刚剪掉的行会被当成「客户端有而我们没有」并回。
_auto_retired: dict[str, frozenset[int]] = {}


def set_auto_retired_ids(mapping: Mapping[str, Sequence[int]] | None) -> None:
    """设置自动退役集合（表名大小写不敏感）。"""
    global _auto_retired
    _auto_retired = {
        str(table).lower(): frozenset(int(item) for item in ids or [])
        for table, ids in (mapping or {}).items()
    }


def clear_auto_retired_ids() -> None:
    """清空自动退役集合。"""
    set_auto_retired_ids(None)


@contextmanager
def auto_retired_scope(mapping: Mapping[str, Sequence[int]] | None) -> Iterator[None]:
    """作用域内把 ``mapping`` 并入退役集合，退出时恢复原值。"""
    global _auto_retired
    previous = dict(_auto_retired)
    set_auto_retired_ids(mapping)
    try:
        yield
    finally:
        _auto_retired = previous


def merge_table(
    table: str,
    our_path: Path,
    out_path: Path,
    client_paths: Sequence[Path] | None = None,
    *,
    client_source: str | None = None,
    client_form: str | None = None,
    client_copies: Sequence[dict[str, Any]] | None = None,
) -> TableMergeResult:
    """把客户端各副本的表并入我们维护的表，写出合并结果。

    Args:
        table: 逻辑表名（如 ``Item.dbc``）。
        our_path: 我们维护的源表路径。
        out_path: 合并结果写出路径。
        client_paths: 客户端各档案里这张表的副本（可多份，取并集）。
        client_source: 客户端生效副本的来源档案名（写入结果，供报告）。
        client_form: 客户端生效副本的存放形态（写入结果）。
        client_copies: 各副本的来源与行数（写入结果，供报告）。

    Returns:
        合并结果摘要。

    Raises:
        DbcMergeError: 源表仍含退役行、表无法装载、缺 schema 无法补行或写出失败。
    """
    ours = _read_rows(our_path, table)
    retired = retired_ids(table)
    stale = sorted(retired & ours.ids)
    if stale:
        raise DbcMergeError(
            f"表 {table} 源文件仍含退役行 {stale[:10]}（名单 {settings.dbc_retired_file.name}）："
            "退役行必须先从 data/wow-dbc 源表删除再构建"
        )
    result = TableMergeResult(
        table=table,
        client_source=client_source,
        client_form=client_form,
        our_rows=len(ours.ids),
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    copies = list(client_paths or [])
    if client_copies:
        result.client_copies = list(client_copies)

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
    # 被盖住的旧副本可能是更老的表结构（字段数不同），并进来会写坏表；
    # 跳过即可——它们本来就轮不到生效。
    mergeable: list[tuple[Path, _Rows]] = []
    for path, rows in zip(copies, theirs):
        if rows.shape != ours.shape:
            logger.warning(
                "跳过字段布局不同的客户端副本：%s（%s，客户端 %s）",
                path,
                table,
                rows.shape,
            )
            continue
        mergeable.append((path, rows))

    client_ids: set[int] = set()
    for _path, rows in mergeable:
        client_ids |= rows.ids
    # 退役行：我们发布过、现已退场，档案里有也不并回（源表残留已在入口报错）。
    result.retired_skipped = sorted(retired & client_ids)
    client_ids -= retired
    # 冲突只跟**生效的那份**比：被盖住的旧副本是更老的值，拿它们比会得到
    # 一大堆「冲突」，但那些行本来就轮不到生效，比了也没意义。
    effective = theirs[0]
    conflicts = {
        rid for rid in ours.ids & effective.ids if ours.digests[rid] != effective.digests[rid]
    }
    result.client_rows = len(effective.ids)
    result.conflict_ids = sorted(conflicts)
    missing = sorted(client_ids - ours.ids)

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

    try:
        our_dbc = DBCFile(our_path).load()
    except (DBCError, OSError) as exc:
        raise DbcMergeError(f"无法装载表 {table}：{exc}") from exc
    our_ids = {int(record.get("ID")) for record in our_dbc.records if record.get("ID")}
    for path, rows in mergeable:
        if not (rows.ids & set(missing)):
            continue
        try:
            their_dbc = DBCFile(path).load()
        except (DBCError, OSError) as exc:
            raise DbcMergeError(f"无法装载表 {table}：{exc}") from exc
        for record in their_dbc.records:
            rid = record.get("ID")
            if rid is None:
                continue
            rid = int(rid)
            if rid in our_ids or rid in retired:
                continue
            our_dbc.add(**record.to_dict())
            our_ids.add(rid)
            result.restored_ids.append(rid)
        del their_dbc

    _sort_records_by_id(our_dbc)
    try:
        our_dbc.save(out_path)
    except (DBCError, OSError) as exc:
        raise DbcMergeError(f"写出合并表 {table} 失败：{exc}") from exc
    result.merged_rows = len(our_dbc.records)
    result.restored_ids.sort()
    return result


def resolve_client_tables(
    table: str,
    state: ClientState,
) -> list[ResolvedFile]:
    """解析发行方各档案里这张表的全部副本（生效的那份在最前）。

    发行方档案不依赖客户端卷挂载：patch-5 全量内容基线由
    ``get_client_state`` 注册为发行方档案，卷未挂载时合并照样并入它的行。

    Args:
        table: 逻辑表名（如 ``Item.dbc``）。
        state: 客户端状态视图。

    Returns:
        副本列表；客户端没有该表时为空。
    """
    return state.resolve_dbc_copies(table, scope="publisher")


def resolve_merge_copies(
    table: str,
    state: ClientState,
) -> list[ResolvedFile]:
    """解析补丁合并的基线副本：发行方档案 + 正式补丁基线。

    正式补丁基线（workspace/baseline 快照 + dist 现存批次）不依赖挂载
    客户端卷：玩家装上我们正式补丁后的生效状态就是它的表内容，且每期
    发布都经过行保全校验（基线 ⊇ 当时客户端状态）。发行方档案在前
    （含第三方补丁行），基线档案殿后补并集。
    """
    copies = resolve_client_tables(table, state)
    seen = {(copy.archive.path, copy.inner_path) for copy in copies}
    for copy in state.baseline_table_copies(table):
        if (copy.archive.path, copy.inner_path) not in seen:
            copies.append(copy)
            seen.add((copy.archive.path, copy.inner_path))
    return copies


def merge_client_table(
    table: str,
    our_path: Path,
    out_path: Path,
    state: ClientState,
) -> TableMergeResult:
    """把客户端各副本的表并入我们维护的表，写出合并结果。

    客户端没有该表时直接拷贝我们的文件。合并基线只取发行方档案——我们
    自己的旧补丁不算「客户端已有的行」。

    要并的是**所有**副本而不只是生效的那份：玩家删掉某个补丁后生效的会
    变成旧副本，我们的表少了那些行，客户端就会掉内容。

    Args:
        table: 逻辑表名（如 ``Item.dbc``）。
        our_path: 我们维护的源表路径。
        out_path: 合并结果写出路径。
        state: 客户端状态视图。

    Returns:
        合并结果摘要。

    Raises:
        DbcMergeError: 表无法装载、缺 schema 无法补行或写出失败。
    """
    copies = resolve_merge_copies(table, state)
    if not copies:
        return merge_table(table, our_path, out_path, None)
    paths = [state.extract_table(copy, name=table) for copy in copies]
    details = [
        {"archive": copy.archive.label, "form": copy.form, "rows": len(dbc_ids(path.read_bytes()))}
        for copy, path in zip(copies, paths)
    ]
    return merge_table(
        table,
        our_path,
        out_path,
        paths,
        client_source=copies[0].archive.label,
        client_form=copies[0].form,
        client_copies=details,
    )


def verify_row_preservation(
    merged_path: Path, client_path: Path, *, table: str | None = None
) -> list[int]:
    """校验合并结果是否覆盖客户端全部行。

    Args:
        merged_path: 合并后的表路径。
        client_path: 客户端生效的表路径。
        table: 逻辑表名；给出时退役行名单内的 ID 不算缺失。

    Returns:
        合并结果里缺失的客户端行 ID（空列表表示通过）。
    """
    merged = _read_rows(merged_path, "合并结果")
    client = _read_rows(client_path, "客户端")
    missing = client.ids - merged.ids
    if table is not None:
        missing -= retired_ids(table)
    return sorted(missing)


def merge_with_client_state(
    tables: list[str],
    our_dir: Path,
    out_dir: Path,
    state: ClientState,
) -> list[TableMergeResult]:
    """把一组表与客户端生效版本合并，写到 out_dir。

    Args:
        tables: 逻辑表名列表。
        our_dir: 我们维护的源表目录。
        out_dir: 合并结果输出目录。
        state: 客户端状态视图。

    Returns:
        每张表的合并结果。

    Raises:
        DbcMergeError: 合并后仍缺客户端行（阻断式校验）。
    """
    results: list[TableMergeResult] = []
    for table in tables:
        our_path = our_dir / table
        if not our_path.is_file():
            continue
        copies = resolve_merge_copies(table, state)
        client_paths = [state.extract_table(copy, name=table) for copy in copies]
        result = merge_table(
            table,
            our_path,
            out_dir / table,
            client_paths,
            client_source=copies[0].archive.label if copies else None,
            client_form=copies[0].form if copies else None,
        )
        for client_path in client_paths:
            result.missing_ids = verify_row_preservation(out_dir / table, client_path, table=table)
            if result.missing_ids:
                raise DbcMergeError(
                    f"{table} 合并后仍缺客户端行 {len(result.missing_ids)} 条"
                    f"（前 10 条：{result.missing_ids[:10]}）"
                )
        results.append(result)
    return results


def verify_mpq_preserves_client_rows(
    mpq_path: Path, state: ClientState, tables: Sequence[str] | None = None
) -> list[str]:
    """校验补丁 MPQ 里的表是否覆盖客户端生效表的全部行。

    发布前的最后一道闸：MPQ 里我们发布的表必须是客户端表的超集。

    Args:
        mpq_path: 待校验的 MPQ 路径。
        state: 客户端状态视图。
        tables: 补丁里 DBFilesClient 表名清单（如 ``["Item.dbc", ...]``）。
            混淆包剥除 (listfile) 后无法从清单枚举表名，必须显式传入；
            非混淆包可省略（按清单自动发现）。

    Returns:
        问题描述列表（空列表表示通过）。

    Raises:
        DbcMergeError: 混淆包未传 tables（无法枚举表名，空转放行等于丢行）。
    """
    problems: list[str] = []
    listing = mpq_listing(mpq_path)
    shipped: dict[str, str] = {}
    for normalized, original in listing.items():
        if not normalized.startswith(DBFilesClient_PREFIX):
            continue
        shipped[normalized[len(DBFilesClient_PREFIX) :]] = original

    if not shipped and tables is None:
        if any(name.endswith(".dbc") for name in listing):
            # 清单里有 .dbc 却一个 DBFilesClient 路径都没有 = 混淆包。
            # 静默返回空会让行保全校验空转（2026-12-13 补丁丢行实锤）。
            raise DbcMergeError(
                f"{mpq_path.name} 是混淆包，无法从清单枚举表名；"
                "请传入 tables（构建 manifest 的 DBFilesClient 清单）再校验"
            )
        return []

    for table in tables or []:
        shipped.setdefault(table.lower(), f"DBFilesClient\\{table}")

    for table in sorted(shipped):
        merged_bytes = mpq_read(mpq_path, shipped[table])
        merged_shape = dbc_shape(merged_bytes)
        if merged_shape is None:
            problems.append(f"{table} 在 MPQ 中不是有效的 WDBC 文件")
            continue
        # 退役行是我们主动撤回的，不算「比已发布补丁少行」。
        retired = retired_ids(table)
        copies = state.resolve_dbc_copies(table, scope="publisher")
        # 正式补丁基线（自存快照 + dist 现存批次）：客户端卷不可用时校验
        # 仍有依据——新补丁不得比我们已发布的补丁少任何行。
        seen = {(copy.archive.path, copy.inner_path) for copy in copies}
        for copy in state.baseline_table_copies(table):
            if (copy.archive.path, copy.inner_path) not in seen:
                copies.append(copy)
        merged_ids = dbc_ids(merged_bytes)
        for copy in copies:
            client_path = state.extract_table(copy, name=table)
            client_bytes = client_path.read_bytes()
            client_shape = dbc_shape(client_bytes)
            if client_shape is None or client_shape[1:] != merged_shape[1:]:
                # 字段布局不同的是更老的表版本，本来就轮不到生效
                continue
            missing = sorted(dbc_ids(client_bytes) - merged_ids - retired)
            if missing:
                problems.append(
                    f"{table} 缺少客户端的 {len(missing)} 行（来源 {copy.archive.label}，"
                    f"前 10 条：{missing[:10]}）"
                )
    return problems


__all__ = [
    "DbcMergeError",
    "TableMergeResult",
    "load_retired_ids",
    "merge_client_table",
    "merge_table",
    "merge_with_client_state",
    "resolve_client_tables",
    "resolve_merge_copies",
    "retired_ids",
    "verify_mpq_preserves_client_rows",
    "verify_row_preservation",
]
