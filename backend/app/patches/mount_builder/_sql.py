"""补丁 SQL 文件生成。

调试构建把 SQL 写进 job 目录（``workspace/patch-jobs/<job>/sql/``，不入 git），
发布构建（``patch build --release``）才写模块 ``updates/mounts/{id:04d}_{slug}/``
（MCC git 树）。文件字节稳定：头部不带 Job/Date，内容不变则不写——重建不产生
git 噪声，``updates`` 账本 hash 可信，「Reapplying」只在内容真变时出现。

loot 删除语义：自定义物品（entry ≥ CUSTOM_ITEM_MIN_ENTRY，只有我们用）对三张
loot 表各一句 ``DELETE … WHERE `Item` = X``，挂点变更/删除不再遗留旧行；复用
的官方物品保持 ``(Entry, Item)``，不碰官方在其他 Entry 下的行。YAML 已无 drop
而模块里仍有 loot 文件 → 重写为仅含 DELETE 的墓碑（文件名不变，AC 更新器按
hash 变化重新应用，把「移除掉落」传播到已导入旧版的库）。

lootid 回填：``drop.set_lootid`` 的款在 loot 文件尾部追加 ``UPDATE creature_template
SET lootid = entry WHERE … lootid = 0``（生物没有尸体掉落表时掉落行不生效，如
阵营首领）；墓碑把它还原为 0，调试回滚走同一助手。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from app.core.paths import sql_link_dir, sql_mounts_dir
from app.patches.build_log import log
from app.patches.constants import LOOT_TABLES, SQL_TYPE_LABELS, SqlTable
from app.patches.context import JobContext, ensure_sql_symlink, sanitize_model_folder
from app.patches.sql_parsing import (
    INSERT_RE,
    lootid_backfill_entries,
    render_lootid_backfill,
    render_lootid_restore,
    split_sql_values,
)
from app.resources.repository import resource_slug
from app.schemas.resource import Resource

from ._sql_delete import build_delete_where_clause, is_custom_item, sql_value

SqlOutput = Literal["job", "module"]

# 实写：written / unchanged / tombstone；dry-run 预判：new / changed / unchanged
SqlFileStatus = Literal["written", "unchanged", "tombstone", "new", "changed"]


@dataclass(frozen=True)
class SqlFileResult:
    path: Path
    status: SqlFileStatus


@dataclass(frozen=True)
class SqlGenResult:
    # 本次输出负责的全部文件（add + loot/墓碑）；dry-run 时为预期路径
    files: list[Path]
    results: list[SqlFileResult]


def job_item_entry(ctx: JobContext) -> int | None:
    """从现场构建的 SQL 计划中提取该坐骑 item_template 的 entry。"""
    for table in ctx.sql_plan.tables:
        if table.name == SqlTable.ITEM_TEMPLATE and table.records:
            return int(table.records[0].get("entry") or 0) or None
    return None


def sql_output_dir(ctx: JobContext, output: SqlOutput) -> Path:
    """SQL 输出目录：job → 任务目录 sql/；module → 模块 {type}/{id:04d}_{slug}/。"""
    if output == "job":
        return ctx.job_dir / "sql"
    resource = ctx.resource
    resource_id = int(resource.id or 0)
    # 变装原生款没有模型目录，短名回落目标名（Costume.slug）
    slug = sanitize_model_folder(resource_slug(resource) or ctx.job_id)
    type_root = (
        sql_mounts_dir()
        if resource.resource_type == "mount"
        else sql_link_dir() / f"{resource.resource_type}s"
    )
    return type_root / f"{resource_id:04d}_{slug}"


def _split_tables(ctx: JobContext) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    add_tables: list[dict[str, Any]] = []
    loot_tables: list[dict[str, Any]] = []
    for table in ctx.sql_plan.tables:
        table_dict = table.model_dump()
        if table.name in LOOT_TABLES:
            loot_tables.append(table_dict)
        else:
            add_tables.append(table_dict)
    return add_tables, loot_tables


def _sql_header(title: str, resource_id: int) -> list[str]:
    return [
        "-- ============================================================",
        f"-- mod-custom-content: {title}",
        f"-- Resource ID: {resource_id:04d}",
        "-- Author: acore-resouces build-mount-patch",
        "-- Database: db-world",
        "-- ============================================================",
        "",
    ]


def _item_delete_lines(items: list[int]) -> list[str]:
    """自定义物品按 Item 删：三张 loot 表各一句，覆盖该坐骑的全部掉落。"""
    lines = [
        f"DELETE FROM `{table}` WHERE `Item` = {item};" for item in items for table in LOOT_TABLES
    ]
    if lines:
        lines.append("")
    return lines


def _custom_loot_items(loot_tables: list[dict[str, Any]]) -> list[int]:
    items: list[int] = []
    for table in loot_tables:
        for record in table.get("records", []):
            item = record.get("Item")
            if item is not None and is_custom_item(item) and int(item) not in items:
                items.append(int(item))
    return items


def _render_records(tables: list[dict[str, Any]], prelude: list[str]) -> str:
    lines = list(prelude)
    for table in tables:
        table_name = table["name"]
        for record in table.get("records", []):
            where_clause = build_delete_where_clause(table_name, record)
            if where_clause is not None:
                lines.append(f"DELETE FROM `{table_name}` WHERE {where_clause};")
            columns = ", ".join(f"`{k}`" for k in record)
            values = ", ".join(sql_value(v) for v in record.values())
            lines.append(f"INSERT INTO `{table_name}` ({columns})")
            lines.append(f"VALUES ({values});")
            lines.append("")
    return "\n".join(lines)


def render_add_sql(ctx: JobContext, tables: list[dict[str, Any]] | None = None) -> str:
    """渲染 add 文件（四件套 + vehicle 等非 loot 表）。"""
    add_tables, _ = _split_tables(ctx) if tables is None else (tables, [])
    resource = ctx.resource
    type_label = SQL_TYPE_LABELS.get(resource.resource_type, resource.resource_type)
    name = resource.official_db.name or ctx.job_id
    header = _sql_header(f"自定义{type_label}：{name}", int(resource.id))
    return _render_records(add_tables, header)


def _lootid_backfill_lines(resource: Resource) -> list[str]:
    """drop.set_lootid：生物 lootid = 0 时回填为自身 entry，loot 文件的掉落行才会生效。

    主挂点与 ``additional`` 追加挂点逐条出语句（按 entry 去重）。
    """
    drop = resource.drop
    entries: list[int] = []
    for spot in (drop, *drop.additional):
        if spot.set_lootid and spot.source == "creature" and spot.entry:
            entry = int(spot.entry)
            if entry not in entries:
                entries.append(entry)
    if not entries:
        return []
    return [
        "-- 尸体掉落开关：该生物 lootid = 0（没有尸体掉落表），回填为自身 entry 使上面的掉落行生效",
        *(render_lootid_backfill(entry) for entry in entries),
        "",
    ]


def render_loot_sql(ctx: JobContext, tables: list[dict[str, Any]] | None = None) -> str:
    """渲染 loot 文件；无 loot 计划时返回空串。"""
    loot_tables = _split_tables(ctx)[1] if tables is None else tables
    if not loot_tables:
        return ""
    resource = ctx.resource
    type_label = SQL_TYPE_LABELS.get(resource.resource_type, resource.resource_type)
    name = resource.official_db.name or ctx.job_id
    header = _sql_header(f"{type_label}掉落：{name}", int(resource.id))
    prelude = header + _item_delete_lines(_custom_loot_items(loot_tables))
    text = _render_records(loot_tables, prelude)
    backfill = _lootid_backfill_lines(resource)
    return text + ("\n" + "\n".join(backfill) if backfill else "")


_DELETE_LINE_RE = re.compile(r"^DELETE FROM `(?P<table>\w+)` WHERE (?P<where>.*);$", re.MULTILINE)


def _old_loot_pairs(text: str) -> list[tuple[str, int | None, int | None]]:
    """从旧 loot 文件的 INSERT 语句里提取 (表, Entry, Item)。"""
    pairs: list[tuple[str, int | None, int | None]] = []
    for match in INSERT_RE.finditer(text):
        if match.group("table") not in LOOT_TABLES:
            continue
        columns = [c.strip().strip("`") for c in match.group("columns").split(",")]
        values = split_sql_values(match.group("values"))
        entry = item = None
        if "Entry" in columns:
            idx = columns.index("Entry")
            if idx < len(values) and values[idx].lstrip("-").isdigit():
                entry = int(values[idx])
        if "Item" in columns:
            idx = columns.index("Item")
            if idx < len(values) and values[idx].lstrip("-").isdigit():
                item = int(values[idx])
        pairs.append((match.group("table"), entry, item))
    return pairs


def render_tombstone_sql(old_text: str, ctx: JobContext) -> str:
    """墓碑 = 新头 + 旧文件 loot 表的全部 DELETE + 旧 INSERT 对应行的删除。

    自定义物品按 Item 删（三表）；复用的官方物品只删旧的 (Entry, Item)；
    旧的 lootid 回填还原为 0。对墓碑自身再渲染必须字节不变（墓碑长期保留、
    每次发布都重新生成）。
    """
    resource = ctx.resource
    type_label = SQL_TYPE_LABELS.get(resource.resource_type, resource.resource_type)
    name = resource.official_db.name or ctx.job_id
    lines = _sql_header(f"{type_label}掉落（已移除）：{name}", int(resource.id))
    return "\n".join(lines + _tombstone_body(old_text)) + "\n"


def _split_old_loot(old_text: str) -> tuple[list[int], list[str]]:
    """旧 INSERT 对应行的删除：自定义物品收集 Item（稍后三表按 Item 删），官方物品直接出删除行。"""
    items: list[int] = []
    pair_lines: list[str] = []
    for table, entry, item in _old_loot_pairs(old_text):
        if item is not None and is_custom_item(item):
            if item not in items:
                items.append(item)
        elif entry is not None and item is not None:
            pair_lines.append(f"DELETE FROM `{table}` WHERE `Entry` = {entry} AND `Item` = {item};")
    return items, pair_lines


def _tombstone_body(old_text: str) -> list[str]:
    """墓碑正文（去重）：旧 loot DELETE + 旧 INSERT 对应行的删除 + lootid 回填还原。"""
    body: list[str] = []
    seen: set[str] = set()

    def _add(line: str) -> None:
        if line and line not in seen:
            seen.add(line)
            body.append(line)

    items, pair_lines = _split_old_loot(old_text)
    for match in _DELETE_LINE_RE.finditer(old_text):
        if match.group("table") in LOOT_TABLES:
            _add(match.group(0))
    for line in pair_lines:
        _add(line)
    for line in _item_delete_lines(items):
        _add(line)
    for entry in lootid_backfill_entries(old_text):
        _add(render_lootid_restore(entry))
    return body


def _write_if_changed(path: Path, content: str, dry_run: bool) -> SqlFileStatus:
    """字节相同不写；dry-run 只比对不落盘。"""
    if path.is_file():
        try:
            if path.read_text(encoding="utf-8") == content:
                return "unchanged"
        except OSError:
            pass
        status: SqlFileStatus = "changed"
    else:
        status = "new"
    if dry_run:
        return status
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return "written"


def generate_sql(
    ctx: JobContext,
    *,
    output: SqlOutput = "job",
    dry_run: bool = False,
) -> SqlGenResult:
    """为单个资源生成 add / loot 两个 SQL 文件。

    Args:
        ctx: 任务上下文（含现场构建的 SQL 计划）。
        output: ``job`` 写任务目录（调试构建）；``module`` 写模块目录（发布构建）。
        dry_run: 为 True 时只比对现状、返回预期路径与状态，不写文件。

    Returns:
        每个文件的结果；module 输出且 YAML 已无 drop 而旧 loot 文件存在时，
        loot 文件重写为墓碑（status=tombstone）。
    """
    if output == "module" and not dry_run:
        ensure_sql_symlink()

    resource = ctx.resource
    resource_id = int(resource.id or 0)
    if resource_id <= 0:
        log(f"  跳过：资源缺少合法 ID ({ctx.job_id})")
        return SqlGenResult([], [])

    out_dir = sql_output_dir(ctx, output)
    add_file = out_dir / f"{resource_id:04d}_{resource.resource_type}_add.sql"
    loot_file = out_dir / f"{resource_id:04d}_{resource.resource_type}_loot.sql"

    add_tables, loot_tables = _split_tables(ctx)
    results: list[SqlFileResult] = []
    if add_tables:
        results.append(
            SqlFileResult(
                add_file, _write_if_changed(add_file, render_add_sql(ctx, add_tables), dry_run)
            )
        )
    if loot_tables:
        results.append(
            SqlFileResult(
                loot_file, _write_if_changed(loot_file, render_loot_sql(ctx, loot_tables), dry_run)
            )
        )
    elif output == "module" and loot_file.is_file():
        status = _write_if_changed(
            loot_file, render_tombstone_sql(loot_file.read_text(encoding="utf-8"), ctx), dry_run
        )
        if status in ("written", "changed"):
            status = "tombstone"
        results.append(SqlFileResult(loot_file, status))

    return SqlGenResult(files=[r.path for r in results], results=results)
