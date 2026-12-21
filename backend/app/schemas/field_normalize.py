"""可选字段空值归一化：YAML 里的空串或字符串字段的 0 视为未设置。"""

from __future__ import annotations

from typing import Any, get_type_hints

from pydantic import BaseModel


def normalize_optional_field(value: Any, hint: Any | None) -> Any:
    """归一化可选字段的空值：空字符串或字符串字段的 0 转为 None。"""
    if value == "":
        return None
    if hint == (str | None) and value == 0:
        return None
    return value


def normalize_dict_values(data: dict[str, Any], cls: type[BaseModel]) -> dict[str, Any]:
    """根据模型字段类型归一化字典中的未设置值。"""
    hints = get_type_hints(cls)
    return {k: normalize_optional_field(v, hints.get(k)) for k, v in data.items()}
