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
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from app.core.paths import sql_link_dir, sql_mounts_dir
from app.dbc.constants import CUSTOM_ITEM_MIN_ENTRY
from app.patches.build_log import log
from app.patches.constants import SqlTable
from app.patches.context import JobContext, ensure_sql_symlink, sanitize_model_folder
from app.patches.errors import MountPatchBuilderError
from app.patches.sql_parsing import INSERT_RE, split_sql_values

# SQL 生成文案：子目录名 / 文件名后缀 / 标题标签按资源类型区分。
# mount 沿用历史「mounts/0001_x/0001_mount_add.sql」命名，不破坏幂等扫描。
SQL_TYPE_LABELS: dict[str, str] = {"mount": "坐骑", "pet": "小宠物"}

LOOT_TABLES = (
    SqlTable.CREATURE_LOOT_TEMPLATE,
    SqlTable.GAMEOBJECT_LOOT_TEMPLATE,
    SqlTable.ITEM_LOOT_TEMPLATE,
)

# 单列主键表 → DELETE 定位列；未登记的表不猜列（见 _primary_key_column）
TABLE_PRIMARY_KEYS: dict[str, str] = {
    SqlTable.CREATURE_MODEL_INFO: "DisplayID",
    SqlTable.CREATURE_TEMPLATE: "entry",
    SqlTable.ITEM_TEMPLATE: "entry",
}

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


def _sql_value(value: Any) -> str:
    """将 Python 值转为 SQL 字面量。"""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    escaped = str(value).replace("'", "''")
    return f"'{escaped}'"


def is_custom_item(entry: Any) -> bool:
    """物品 entry 是否落在我们的自定义段（可按 Item 整体删除）。"""
    try:
        return int(entry) >= CUSTOM_ITEM_MIN_ENTRY
    except (TypeError, ValueError):
        return False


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
    slug = sanitize_model_folder(str(resource.model_folder or ctx.job_id))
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
            values = ", ".join(_sql_value(v) for v in record.values())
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
    return _render_records(loot_tables, prelude)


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

    自定义物品按 Item 删（三表）；复用的官方物品只删旧的 (Entry, Item)。
    对墓碑自身再渲染必须字节不变（墓碑长期保留、每次发布都重新生成）。
    """
    resource = ctx.resource
    type_label = SQL_TYPE_LABELS.get(resource.resource_type, resource.resource_type)
    name = resource.official_db.name or ctx.job_id
    lines = _sql_header(f"{type_label}掉落（已移除）：{name}", int(resource.id))
    body: list[str] = []
    seen: set[str] = set()

    def _add(line: str) -> None:
        if line and line not in seen:
            seen.add(line)
            body.append(line)

    items: list[int] = []
    for match in _DELETE_LINE_RE.finditer(old_text):
        if match.group("table") in LOOT_TABLES:
            _add(match.group(0))
    for table, entry, item in _old_loot_pairs(old_text):
        if item is not None and is_custom_item(item):
            if item not in items:
                items.append(item)
        elif entry is not None and item is not None:
            _add(f"DELETE FROM `{table}` WHERE `Entry` = {entry} AND `Item` = {item};")
    for line in _item_delete_lines(items):
        _add(line)
    return "\n".join(lines + body) + "\n"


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


# 复合主键表的 DELETE 定位列（loot 表另有按 Item 的整体删除，单列主键表走 _primary_key_column）。
COMPOSITE_KEY_COLUMNS: dict[str, tuple[str, ...]] = {
    SqlTable.CREATURE_TEMPLATE_MODEL: ("CreatureID", "Idx"),
    SqlTable.NPC_SPELLCLICK_SPELLS: ("npc_entry", "spell_id"),
    # AC 主键为 (entry, seat_id)
    SqlTable.VEHICLE_TEMPLATE_ACCESSORY: ("entry", "seat_id"),
}


def build_delete_where_clause(table_name: str, record: dict[str, Any]) -> str | None:
    """根据表名构造 DELETE WHERE 子句；不支持主键推断时返回 None。"""
    if table_name in LOOT_TABLES:
        return _loot_where_clause(record)
    key_columns = COMPOSITE_KEY_COLUMNS.get(table_name)
    if key_columns is not None:
        return _where_clause(record, key_columns)
    pk_column = _primary_key_column(table_name)
    pk_value = record.get(pk_column)
    if pk_value is None:
        return None
    return f"`{pk_column}` = {_sql_value(pk_value)}"


def _loot_where_clause(record: dict[str, Any]) -> str | None:
    """Loot 表按 (Entry, Item) 删；自定义物品已由文件头按 Item 整体删除，逐记录再删是冗余。"""
    item = record.get("Item")
    if item is not None and is_custom_item(item):
        return None
    entry = record.get("Entry")
    if entry is None or item is None:
        return None
    return f"`Entry` = {_sql_value(entry)} AND `Item` = {_sql_value(item)}"


def _where_clause(record: dict[str, Any], key_columns: tuple[str, ...]) -> str | None:
    """按给定列组拼等值 AND 条件；任一列缺失返回 None。"""
    values = [record.get(column) for column in key_columns]
    if any(value is None for value in values):
        return None
    return " AND ".join(
        f"`{column}` = {_sql_value(value)}"
        for column, value in zip(key_columns, values, strict=True)
    )


def _primary_key_column(table_name: str) -> str:
    """单列主键表的 DELETE 定位列（复合键与 loot 表在 build_delete_where_clause 有专门分支）。

    Raises:
        MountPatchBuilderError: 表未登记——静默回退 ``ID`` 会让 DELETE 漏行，
            重放 INSERT 撞主键；新表必须先登记。
    """
    try:
        return TABLE_PRIMARY_KEYS[table_name]
    except KeyError:
        raise MountPatchBuilderError(
            f"表 {table_name} 没有登记 DELETE 定位列（TABLE_PRIMARY_KEYS），拒绝生成 SQL："
            "按 `ID` 猜列会漏删旧行，重放 INSERT 会撞主键"
        ) from None
