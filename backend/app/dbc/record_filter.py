"""DBC 记录查询单字段过滤：条件校验、值类型转换与执行。

``reader.query_records`` 的过滤分支：``RecordFilter`` 由 API/CLI 构造，
``apply_record_filter`` 负责校验（值非空 / 操作符合法 / 字段存在）并按字段
类型把原文转成 int/float 后交给 ``wow_dbc_tool`` 的 ``DBCFile.query``。
"""

from __future__ import annotations

from dataclasses import dataclass

from wow_dbc_tool import DBCFile, DBCRecord, FieldDef

VALID_OPS = ("eq", "contains", "gt", "lt")


class DbcInvalidQueryError(ValueError):
    """查询参数非法（字段不存在、操作符不支持或值类型不匹配）。"""


@dataclass(frozen=True)
class RecordFilter:
    """记录查询单字段过滤条件。

    Attributes:
        field: 过滤字段名，须存在于表 schema。
        value: 过滤值原文，按字段类型转换（uint32/int32 → int，float → float）。
        op: 操作符，取值见 ``VALID_OPS``（eq / contains / gt / lt）。
    """

    field: str
    value: str | None = None
    op: str = "eq"


def _coerce_value(field: FieldDef, value: str) -> int | float | str:
    """按字段类型转换过滤值，失败抛 DbcInvalidQueryError。"""
    try:
        if field.type in ("uint32", "int32"):
            return int(value)
        if field.type == "float":
            return float(value)
    except ValueError as exc:
        raise DbcInvalidQueryError(
            f"字段 {field.name!r}（{field.type}）不接受值 {value!r}"
        ) from exc
    return value


def apply_record_filter(dbc: DBCFile, record_filter: RecordFilter) -> list[DBCRecord]:
    """按单字段过滤条件取记录。

    Raises:
        DbcInvalidQueryError: 过滤值为空、操作符不支持、字段不存在或值类型不匹配。
    """
    if record_filter.value is None or record_filter.value == "":
        raise DbcInvalidQueryError("指定过滤字段时 value 不能为空")
    if record_filter.op not in VALID_OPS:
        raise DbcInvalidQueryError(
            f"不支持的操作符：{record_filter.op!r}（可选 {'/'.join(VALID_OPS)}）"
        )
    field_def = next((f for f in dbc.schema if f.name == record_filter.field), None)
    if field_def is None:
        raise DbcInvalidQueryError(f"字段不存在：{record_filter.field!r}")
    filter_key = (
        record_filter.field
        if record_filter.op == "eq"
        else f"{record_filter.field}__{record_filter.op}"
    )
    records: list[DBCRecord] = dbc.query(
        **{filter_key: _coerce_value(field_def, record_filter.value)}
    )
    return records
