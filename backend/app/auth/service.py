"""账号中心：本系统自建账号的认证与 CRUD（分发站经 verify 委托验证）。

账号来源两类：本地管理员账号（bcrypt 密码登录，应急后门）与 lokta 主站 SSO
账号（无本地密码，由 `app.auth.sso` 建号并签发令牌）。普通账号的本地密码登录
与委托验证已停用，只保留给管理员。首次启动且用户表为空时，用
AUTH_BOOTSTRAP_ADMIN_PASSWORD 创建初始 admin 账号；未配置则登录接口返回明确的
配置错误提示。查看权限由所属用户组预设决定（见 `app.auth.groups`），admin 隐式
全量。

令牌吊销：登出、改密、改角色都会递增 token_version，中间件按请求回查，旧令牌
立即失效；权限变更实时解析，不吊销令牌。登录按用户名限流（login_throttle），
用户名不存在时也对哑哈希做一次 bcrypt，避免用响应时间探测用户名是否存在。
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import datetime

import bcrypt
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.auth.errors import AccountNotFoundError, AuthServiceError
from app.auth.permissions import effective_permissions
from app.auth.security import AuthError, AuthUser, create_token
from app.auth.throttle import login_throttle
from app.core.config import settings
from app.db.session import Base
from app.models.local_user import LocalUser
from app.models.user_group import UserGroup

BOOTSTRAP_MISSING = (
    "账号尚未初始化：请在 backend/.env 设置 AUTH_BOOTSTRAP_ADMIN_PASSWORD 后重启，"
    "系统将自动创建初始 admin 账号"
)

MIN_PASSWORD_LENGTH = 8

ROLES = ("admin", "viewer")

# 存量库 ALTER 迁移：列名 → 列定义（无迁移框架，create_all 新库 + PRAGMA 旧库）。
# token_version 缺省 0 与已签发旧令牌（无 ver）一致；旧 viewer 无用户组即无权限。
_LEGACY_COLUMNS = {
    "group_id": "INTEGER",
    "portal_user_id": "INTEGER",
    "token_version": "INTEGER NOT NULL DEFAULT 0",
}
_PORTAL_INDEX = "uq_local_user_portal_user_id"

# 用户名不存在时用它走一次 bcrypt，抹平「账号不存在」与「密码错误」的耗时差
_DUMMY_HASH = "$2b$12$d8w8IX7ckd6mc78/c16UU.GTSlMH3v5Nnk1GjO5MOZAVEor14wtt."


@dataclass
class LocalAccount:
    """本地账号摘要（不含密码哈希，供 API 响应）；permissions 为生效权限。"""

    account_id: int
    username: str
    role: str
    permissions: list[str]
    group_id: int | None
    group_name: str | None
    portal_user_id: int | None
    created_at: datetime
    last_login_at: datetime | None


def _ensure_local_table(db: Session) -> None:
    """确保账号相关表存在；存量库缺列/缺唯一索引时补齐（幂等）。"""
    engine = db.get_bind()
    Base.metadata.create_all(bind=engine, tables=[LocalUser.__table__, UserGroup.__table__])
    columns = {row[1] for row in db.execute(text("PRAGMA table_info(local_user)")).fetchall()}
    changed = False
    for name, definition in _LEGACY_COLUMNS.items():
        if name not in columns:
            db.execute(text(f"ALTER TABLE local_user ADD COLUMN {name} {definition}"))
            changed = True
    indexes = {row[1] for row in db.execute(text("PRAGMA index_list(local_user)")).fetchall()}
    if _PORTAL_INDEX not in indexes:
        db.execute(text(f"CREATE UNIQUE INDEX {_PORTAL_INDEX} ON local_user (portal_user_id)"))
        changed = True
    if changed:
        db.commit()


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def _verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


def _validate_new_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AuthServiceError(f"密码长度至少 {MIN_PASSWORD_LENGTH} 位")


def find_user(db: Session, username: str) -> LocalUser | None:
    """按用户名查用户（大小写不敏感，与登录行为一致）。"""
    return (
        db.query(LocalUser).filter(func.upper(LocalUser.username) == func.upper(username)).first()
    )


def ensure_bootstrapped(db: Session) -> None:
    """首次启动：用户表为空时用初始密码创建 admin 账号（幂等）。"""
    _ensure_local_table(db)
    if db.query(func.count(LocalUser.id)).scalar():
        return
    password = settings.auth_bootstrap_admin_password
    if not password:
        return
    _create_user_row(db, username="admin", password=password, role="admin")


def _create_user_row(
    db: Session,
    *,
    username: str,
    password: str,
    role: str,
) -> LocalUser:
    now = datetime.now()
    user = LocalUser(
        username=username,
        password_hash=_hash_password(password),
        role=role,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    return user


def _group_of(db: Session, user: LocalUser) -> UserGroup | None:
    if user.group_id is None:
        return None
    return db.get(UserGroup, user.group_id)


def to_account(user: LocalUser, group: UserGroup | None) -> LocalAccount:
    """把 ORM 行转成账号摘要（生效权限 = admin 全量 / 用户组预设 / 空）。"""
    return LocalAccount(
        account_id=user.id,
        username=user.username,
        role=user.role,
        permissions=effective_permissions(user.role, group.permissions if group else None),
        group_id=user.group_id,
        group_name=group.name if group else None,
        portal_user_id=user.portal_user_id,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


def account_for(db: Session, user: LocalUser) -> LocalAccount:
    """按当前用户组组装账号摘要。"""
    return to_account(user, _group_of(db, user))


def start_session(db: Session, user: LocalUser) -> tuple[str, AuthUser]:
    """更新最后登录时间并按当前用户组签发 JWT。"""
    user.last_login_at = datetime.now()
    db.commit()
    raw = None
    if user.group_id is not None:
        row = db.query(UserGroup.permissions).filter(UserGroup.id == user.group_id).first()
        raw = row[0] if row else None
    permissions = frozenset(effective_permissions(user.role, raw))
    token_version = int(user.token_version or 0)
    token = create_token(user.id, user.username, user.role, permissions, token_version)
    return token, AuthUser(
        account_id=user.id,
        username=user.username,
        role=user.role,
        permissions=permissions,
        token_version=token_version,
    )


def login(db: Session, username: str, password: str) -> tuple[str, AuthUser]:
    """本地管理员账号登录，成功返回 (JWT, 当前用户)。

    仅 admin 角色允许本地密码登录；普通账号请走 lokta 主站 SSO。
    失败抛 AuthServiceError（账号或密码错误 / 未初始化）、LoginThrottledError（限流）
    或 AuthError（JWT 密钥未配置）。
    """
    login_throttle.check(username)
    ensure_bootstrapped(db)
    if not db.query(func.count(LocalUser.id)).scalar():
        raise AuthServiceError(BOOTSTRAP_MISSING)
    if not settings.auth_jwt_secret:
        raise AuthError("AUTH_JWT_SECRET 未配置：请在 backend/.env 设置后重启")
    user = find_user(db, username)
    # 用户名不存在或主站账号（无本地密码）时也对哑哈希走一次 bcrypt，抹平耗时差
    password_hash = user.password_hash if user and user.password_hash else _DUMMY_HASH
    password_ok = _verify_password(password, password_hash)
    if user is None or not password_ok:
        login_throttle.record_failure(username)
        raise AuthServiceError("账号或密码错误")
    if user.role != "admin":
        login_throttle.reset(username)
        raise AuthServiceError("普通账号请使用 lokta 主站账号登录，本地密码登录仅保留给管理员")
    login_throttle.reset(username)
    return start_session(db, user)


def _revoke_tokens(user: LocalUser) -> None:
    """递增令牌版本：该账号已签发的全部令牌立即失效。"""
    user.token_version = int(user.token_version or 0) + 1
    user.updated_at = datetime.now()


def logout(db: Session, account_id: int) -> None:
    """登出：吊销该账号全部已签发令牌（含其他设备上的登录）。"""
    user = get_user(db, account_id)
    _revoke_tokens(user)
    db.commit()


def verify_credentials(
    db: Session,
    username: str,
    password: str,
    delegation_key: str | None,
) -> dict[str, object] | None:
    """分发站委托验证：恒时比较委托密钥，仅管理员账号可验密通过。

    委托密钥未配置时一律拒绝（verify 端点整体禁用）；普通账号已停用本地密码；
    不更新 last_login_at。
    """
    expected = settings.auth_delegation_key
    if not expected or not delegation_key or not hmac.compare_digest(expected, delegation_key):
        return None
    user = find_user(db, username)
    if user is None or not _verify_password(password, user.password_hash or _DUMMY_HASH):
        return None
    if user.role != "admin":
        return None
    return {
        "account_id": user.id,
        "username": user.username,
        "role": user.role,
    }


def get_user(db: Session, account_id: int) -> LocalUser:
    """按 ID 取账号，不存在抛 AccountNotFoundError。"""
    user = db.query(LocalUser).filter(LocalUser.id == account_id).first()
    if user is None:
        raise AccountNotFoundError(f"账号不存在：{account_id}")
    return user


def list_users(db: Session, search: str = "", limit: int = 50) -> list[LocalAccount]:
    """列出本地账号（按 id 升序），支持用户名模糊过滤。"""
    query = db.query(LocalUser, UserGroup).outerjoin(UserGroup, LocalUser.group_id == UserGroup.id)
    if search:
        query = query.filter(LocalUser.username.ilike(f"%{search}%"))
    rows = query.order_by(LocalUser.id).limit(limit).all()
    return [to_account(user, group) for user, group in rows]


def create_user(db: Session, username: str, password: str) -> LocalAccount:
    """创建本地管理员账号（用户名唯一且大小写不敏感、密码 ≥ 8 位）。"""
    _ensure_local_table(db)
    name = username.strip()
    if not name:
        raise AuthServiceError("用户名不能为空")
    _validate_new_password(password)
    if find_user(db, name) is not None:
        raise AuthServiceError(f"用户名已存在：{name}")
    user = _create_user_row(db, username=name, password=password, role="admin")
    return account_for(db, user)


def set_role(db: Session, account_id: int, role: str, *, acting_username: str) -> LocalAccount:
    """修改账号角色（仅 admin 调用）；禁止修改自己的角色，改完即吊销旧令牌。"""
    if role not in ROLES:
        raise AuthServiceError(f"角色无效：{role}（可选 {'/'.join(ROLES)}）")
    user = get_user(db, account_id)
    if user.username == acting_username:
        raise AuthServiceError("不能修改自己的角色")
    user.role = role
    _revoke_tokens(user)
    db.commit()
    return account_for(db, user)


def reset_password(db: Session, account_id: int, new_password: str) -> LocalAccount:
    """管理员重置本地账号密码（无需旧密码）；重置后旧令牌全部失效。"""
    user = get_user(db, account_id)
    if user.portal_user_id is not None:
        raise AuthServiceError("主站账号不使用本地密码，无需重置")
    _validate_new_password(new_password)
    user.password_hash = _hash_password(new_password)
    _revoke_tokens(user)
    db.commit()
    return account_for(db, user)


def delete_user(db: Session, account_id: int, *, acting_username: str) -> None:
    """删除本地账号；禁止删除自己的账号。"""
    user = get_user(db, account_id)
    if user.username == acting_username:
        raise AuthServiceError("不能删除自己的账号")
    db.delete(user)
    db.commit()


def change_own_password(db: Session, account_id: int, old_password: str, new_password: str) -> None:
    """本人改密：校验旧密码后写入新密码（bootstrap admin 的首次改密入口）。

    改完吊销该账号全部旧令牌（含当前会话），前端需用新密码重新登录。
    主站账号在 lokta 主站改密，本系统无本地密码。
    """
    user = get_user(db, account_id)
    if user.portal_user_id is not None:
        raise AuthServiceError("主站账号请在 lokta 主站修改密码")
    if not _verify_password(old_password, user.password_hash):
        raise AuthServiceError("旧密码错误")
    _validate_new_password(new_password)
    user.password_hash = _hash_password(new_password)
    _revoke_tokens(user)
    db.commit()
