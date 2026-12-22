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


def drop_unset_values(data: Any) -> Any:
    """值为 None / 空串的键视为未设置直接剔除，让字段回落模型默认值。

    供带默认值的列表项模型（获取渠道 / 容器内容物）在 before 校验器里调用：
    必填字段被剔除后会以「缺字段」报错，而不是类型错误。
    """
    if not isinstance(data, dict):
        return data
    return {k: v for k, v in data.items() if v is not None and v != ""}
