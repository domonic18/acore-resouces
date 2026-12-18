"""客户端表副本解析与合并编排：发行方档案 + 正式补丁基线。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from app.patches.client_state import (
    ClientState,
    ResolvedFile,
    dbc_ids,
    dbc_shape,
    mpq_listing,
    mpq_read,
)
from app.patches.dbc_merge.errors import DbcMergeError
from app.patches.dbc_merge.merge import (
    ClientCopies,
    TableMergeResult,
    merge_table,
    verify_row_preservation,
)
from app.patches.dbc_merge.retired import RetiredRows

DBFilesClient_PREFIX = "dbfilesclient\\"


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
    *,
    retired: RetiredRows | None = None,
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
        retired: 退役行集合；缺省只读名单文件。

    Returns:
        合并结果摘要。

    Raises:
        DbcMergeError: 表无法装载、缺 schema 无法补行或写出失败。
    """
    copies = resolve_merge_copies(table, state)
    if not copies:
        return merge_table(table, our_path, out_path, None, retired=retired)
    paths = [state.extract_table(copy, name=table) for copy in copies]
    details = [
        {"archive": copy.archive.label, "form": copy.form, "rows": len(dbc_ids(path.read_bytes()))}
        for copy, path in zip(copies, paths, strict=True)
    ]
    client = ClientCopies(
        paths=paths,
        source=copies[0].archive.label,
        form=copies[0].form,
        details=details,
    )
    return merge_table(table, our_path, out_path, client, retired=retired)


def merge_with_client_state(
    tables: list[str],
    our_dir: Path,
    out_dir: Path,
    state: ClientState,
    *,
    retired: RetiredRows | None = None,
) -> list[TableMergeResult]:
    """把一组表与客户端生效版本合并，写到 out_dir。

    Args:
        tables: 逻辑表名列表。
        our_dir: 我们维护的源表目录。
        out_dir: 合并结果输出目录。
        state: 客户端状态视图。
        retired: 退役行集合；缺省只读名单文件。

    Returns:
        每张表的合并结果。

    Raises:
        DbcMergeError: 合并后仍缺客户端行（阻断式校验）。
    """
    retired_rows = retired if retired is not None else RetiredRows.load()
    results: list[TableMergeResult] = []
    for table in tables:
        our_path = our_dir / table
        if not our_path.is_file():
            continue
        copies = resolve_merge_copies(table, state)
        client_paths = [state.extract_table(copy, name=table) for copy in copies]
        client = ClientCopies(
            paths=client_paths,
            source=copies[0].archive.label if copies else None,
            form=copies[0].form if copies else None,
        )
        result = merge_table(table, our_path, out_dir / table, client, retired=retired_rows)
        for client_path in client_paths:
            result.missing_ids = verify_row_preservation(
                out_dir / table, client_path, table=table, retired=retired_rows
            )
            if result.missing_ids:
                raise DbcMergeError(
                    f"{table} 合并后仍缺客户端行 {len(result.missing_ids)} 条"
                    f"（前 10 条：{result.missing_ids[:10]}）"
                )
        results.append(result)
    return results


def verify_mpq_preserves_client_rows(
    mpq_path: Path,
    state: ClientState,
    tables: Sequence[str] | None = None,
    *,
    retired: RetiredRows | None = None,
) -> list[str]:
    """校验补丁 MPQ 里的表是否覆盖客户端生效表的全部行。

    发布前的最后一道闸：MPQ 里我们发布的表必须是客户端表的超集。

    Args:
        mpq_path: 待校验的 MPQ 路径。
        state: 客户端状态视图。
        tables: 补丁里 DBFilesClient 表名清单（如 ``["Item.dbc", ...]``）。
            混淆包剥除 (listfile) 后无法从清单枚举表名，必须显式传入；
            非混淆包可省略（按清单自动发现）。
        retired: 退役行集合；缺省只读名单文件（publish 校验需并入 manifest 的
            ``retired_auto``，否则刚剪掉的行会被误报成「补丁丢行」）。

    Returns:
        问题描述列表（空列表表示通过）。

    Raises:
        DbcMergeError: 混淆包未传 tables（无法枚举表名，空转放行等于丢行）。
    """
    retired_rows = retired if retired is not None else RetiredRows.load()
    listing = mpq_listing(mpq_path)
    shipped = _shipped_client_tables(mpq_path, listing, tables)
    problems: list[str] = []
    for table in sorted(shipped):
        problems.extend(_check_shipped_table(table, shipped[table], mpq_path, state, retired_rows))
    return problems


def _shipped_client_tables(
    mpq_path: Path,
    listing: Mapping[str, str],
    tables: Sequence[str] | None,
) -> dict[str, str]:
    """规范化 MPQ 内 DBFilesClient 表名 → 归档内路径；混淆包未传 tables 时报错。"""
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
        return {}

    for table in tables or []:
        shipped.setdefault(table.lower(), f"DBFilesClient\\{table}")
    return shipped


def _check_shipped_table(
    table: str,
    shipped_path: str,
    mpq_path: Path,
    state: ClientState,
    retired_rows: RetiredRows,
) -> list[str]:
    """校验 MPQ 中单张表是否覆盖客户端（发行方档案 + 正式补丁基线）全部行。"""
    problems: list[str] = []
    merged_bytes = mpq_read(mpq_path, shipped_path)
    merged_shape = dbc_shape(merged_bytes)
    if merged_shape is None:
        return [f"{table} 在 MPQ 中不是有效的 WDBC 文件"]
    # 退役行是我们主动撤回的，不算「比已发布补丁少行」。
    retired_table = retired_rows.for_table(table)
    merged_ids = dbc_ids(merged_bytes)
    for copy in resolve_merge_copies(table, state):
        client_path = state.extract_table(copy, name=table)
        client_bytes = client_path.read_bytes()
        client_shape = dbc_shape(client_bytes)
        if client_shape is None or client_shape[1:] != merged_shape[1:]:
            # 字段布局不同的是更老的表版本，本来就轮不到生效
            continue
        missing = sorted(dbc_ids(client_bytes) - merged_ids - retired_table)
        if missing:
            problems.append(
                f"{table} 缺少客户端的 {len(missing)} 行（来源 {copy.archive.label}，"
                f"前 10 条：{missing[:10]}）"
            )
    return problems
