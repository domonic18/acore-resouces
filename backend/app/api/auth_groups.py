"""用户组与账号分组 API（查看权限预设，仅管理员可访问）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.auth import account_response, service_error
from app.api.deps import get_db, require_admin
from app.auth import groups
from app.auth.errors import AuthServiceError
from app.auth.security import AuthUser
from app.schemas.auth import (
    AccountGroupUpdateRequest,
    AccountOut,
    GroupCreateRequest,
    GroupOut,
    GroupUpdateRequest,
    MessageOut,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _group_response(info: groups.UserGroupInfo) -> GroupOut:
    return GroupOut(
        group_id=info.group_id,
        name=info.name,
        permissions=info.permissions,
        member_count=info.member_count,
    )


@router.get("/groups", response_model=list[GroupOut])
def list_groups(
    db: Session = Depends(get_db),
    _admin: AuthUser = Depends(require_admin),
) -> list[GroupOut]:
    """列出全部用户组及其绑定账号数（仅管理员）。"""
    return [_group_response(info) for info in groups.list_groups(db)]


@router.post("/groups", response_model=GroupOut, status_code=201)
def create_group(
    payload: GroupCreateRequest,
    db: Session = Depends(get_db),
    _admin: AuthUser = Depends(require_admin),
) -> GroupOut:
    """新建用户组（名称+权限预设，仅管理员）。"""
    try:
        info = groups.create_group(db, payload.name, payload.permissions)
    except AuthServiceError as exc:
        raise service_error(exc) from exc
    return _group_response(info)


@router.put("/groups/{group_id}", response_model=GroupOut)
def update_group(
    group_id: int,
    payload: GroupUpdateRequest,
    db: Session = Depends(get_db),
    _admin: AuthUser = Depends(require_admin),
) -> GroupOut:
    """修改用户组名称与权限（成员账号实时生效，仅管理员）。"""
    try:
        info = groups.update_group(db, group_id, payload.name, payload.permissions)
    except AuthServiceError as exc:
        raise service_error(exc) from exc
    return _group_response(info)


@router.delete("/groups/{group_id}", response_model=MessageOut)
def delete_group(
    group_id: int,
    db: Session = Depends(get_db),
    _admin: AuthUser = Depends(require_admin),
) -> MessageOut:
    """删除用户组（仍有账号绑定时拒绝，仅管理员）。"""
    try:
        groups.delete_group(db, group_id)
    except AuthServiceError as exc:
        raise service_error(exc) from exc
    return MessageOut(detail="用户组已删除")


@router.put("/accounts/{account_id}/group", response_model=AccountOut)
def set_account_group(
    account_id: int,
    payload: AccountGroupUpdateRequest,
    db: Session = Depends(get_db),
    _admin: AuthUser = Depends(require_admin),
) -> AccountOut:
    """绑定/解绑账号的用户组（null = 未分组，仅管理员）。"""
    try:
        account = groups.set_account_group(db, account_id, payload.group_id)
    except AuthServiceError as exc:
        raise service_error(exc) from exc
    return account_response(account)
