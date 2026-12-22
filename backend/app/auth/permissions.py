"""查看权限码与权限集合解析：用户组预设与实时生效权限的唯一真相源。"""

from __future__ import annotations

import json

from app.auth.errors import AuthServiceError
from app.models.resource_registry import ALL_RESOURCE_TYPES

# viewer 可配置的查看权限码（用户组 permissions 存 JSON 数组）
# dist 为分发站权限；资源查看码从资源类型注册表派生
PERMISSION_CODES = ("dist", *ALL_RESOURCE_TYPES)
# 资源查看权限码（PERMISSION_CODES 的资源子集），viewer 按前缀路由与 /api/preview 门控共用
RESOURCE_PERM_CODES = ALL_RESOURCE_TYPES


def parse_permissions(raw: str | None) -> list[str]:
    """解析权限 JSON；未知码过滤、去重排序，坏值回退空集。"""
    try:
        values = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(values, list):
        return []
    known = set(PERMISSION_CODES)
    return sorted({v for v in values if isinstance(v, str) and v in known})


def validate_permissions(permissions: list[str]) -> list[str]:
    """权限码校验 + 去重排序；出现未知码抛 AuthServiceError。"""
    unknown = [p for p in permissions if p not in PERMISSION_CODES]
    if unknown:
        raise AuthServiceError(
            f"权限无效：{'、'.join(unknown)}（可选 {'/'.join(PERMISSION_CODES)}）"
        )
    return sorted(set(permissions))


def effective_permissions(role: str, raw: str | None) -> list[str]:
    """生效权限：admin 隐式全量；viewer 取所属用户组预设（未分组为空）。"""
    if role == "admin":
        return sorted(PERMISSION_CODES)
    return parse_permissions(raw)
