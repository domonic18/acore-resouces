"""用户组管理：查看权限预设的 CRUD 与账号绑定（仅 admin 调用）。

账号绑定用户组即获得该组权限，未分组则无查看权限；权限由中间件按请求实时
解析（`load_account_state`），改用户组或改绑定立即生效，不吊销已签发令牌。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.errors import AuthServiceError, GroupNotFoundError
from app.auth.permissions import parse_permissions, validate_permissions
from app.auth.service import LocalAccount, account_for, get_user
from app.models.local_user import LocalUser
from app.models.user_group import UserGroup

MAX_GROUP_NAME_LENGTH = 32


@dataclass
class UserGroupInfo:
    """用户组摘要（供 API 响应）。"""

    group_id: int
    name: str
    permissions: list[str]
    member_count: int


def _validate_name(db: Session, name: str, *, exclude_id: int | None = None) -> str:
    value = name.strip()
    if not value:
        raise AuthServiceError("用户组名称不能为空")
    if len(value) > MAX_GROUP_NAME_LENGTH:
        raise AuthServiceError(f"用户组名称过长（最多 {MAX_GROUP_NAME_LENGTH} 字）")
    query = db.query(UserGroup).filter(func.lower(UserGroup.name) == value.lower())
    if exclude_id is not None:
        query = query.filter(UserGroup.id != exclude_id)
    if query.first() is not None:
        raise AuthServiceError(f"用户组已存在：{value}")
    return value


def _get_group(db: Session, group_id: int) -> UserGroup:
    group = db.get(UserGroup, group_id)
    if group is None:
        raise GroupNotFoundError(f"用户组不存在：{group_id}")
    return group


def _member_count(db: Session, group_id: int) -> int:
    return int(
        db.query(func.count(LocalUser.id)).filter(LocalUser.group_id == group_id).scalar() or 0
    )


def _to_info(group: UserGroup, member_count: int) -> UserGroupInfo:
    return UserGroupInfo(
        group_id=group.id,
        name=group.name,
        permissions=parse_permissions(group.permissions),
        member_count=member_count,
    )


def list_groups(db: Session) -> list[UserGroupInfo]:
    """列出全部用户组（按 id 升序），附带绑定账号数。"""
    rows = (
        db.query(UserGroup, func.count(LocalUser.id))
        .outerjoin(LocalUser, LocalUser.group_id == UserGroup.id)
        .group_by(UserGroup.id)
        .order_by(UserGroup.id)
        .all()
    )
    return [_to_info(group, int(count)) for group, count in rows]


def create_group(db: Session, name: str, permissions: list[str]) -> UserGroupInfo:
    """新建用户组：名称去空白且不重名（大小写不敏感）、权限须为已知权限码。"""
    value = _validate_name(db, name)
    validated = validate_permissions(permissions)
    now = datetime.now()
    group = UserGroup(
        name=value,
        permissions=_dump_permissions(validated),
        created_at=now,
        updated_at=now,
    )
    db.add(group)
    db.commit()
    db.refresh(group)
    return _to_info(group, 0)


def update_group(db: Session, group_id: int, name: str, permissions: list[str]) -> UserGroupInfo:
    """修改用户组名称与权限（成员账号的生效权限随请求实时变化）。"""
    group = _get_group(db, group_id)
    value = _validate_name(db, name, exclude_id=group_id)
    validated = validate_permissions(permissions)
    group.name = value
    group.permissions = _dump_permissions(validated)
    group.updated_at = datetime.now()
    db.commit()
    return _to_info(group, _member_count(db, group_id))


def delete_group(db: Session, group_id: int) -> None:
    """删除用户组；仍有账号绑定时拒绝（避免静默清空成员权限）。"""
    group = _get_group(db, group_id)
    count = _member_count(db, group_id)
    if count:
        raise AuthServiceError(f"仍有 {count} 个账号绑定该用户组，请先调整后再删除")
    db.delete(group)
    db.commit()


def set_account_group(db: Session, account_id: int, group_id: int | None) -> LocalAccount:
    """绑定/解绑账号的用户组（group_id=None 即未分组，无查看权限）。"""
    user = get_user(db, account_id)
    if group_id is not None:
        _get_group(db, group_id)
    user.group_id = group_id
    user.updated_at = datetime.now()
    db.commit()
    return account_for(db, user)


def _dump_permissions(permissions: list[str]) -> str:
    """校验后的有序权限码写库为 JSON 数组字符串。"""
    return json.dumps(permissions)
