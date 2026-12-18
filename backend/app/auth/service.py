"""账号中心：本系统自建账号的认证与 CRUD（分发站经 verify 委托验证）。

登录流程：SQLite `local_user` 表（bcrypt 哈希）校验 → 更新 last_login_at →
签发 JWT（含 perms 权限集合、过期时间与令牌版本 ver）。首次启动且用户表为空时，
用 AUTH_BOOTSTRAP_ADMIN_PASSWORD 创建初始 admin 账号；未配置则登录接口返回明确的
配置错误提示。viewer 权限（dist/mount/pet/npc）存 permissions JSON 列；
admin 隐式全量。

令牌吊销：登出、改密、改角色、改权限都会递增 token_version，中间件按请求回查，
旧令牌立即失效。登录按用户名限流（login_throttle），用户名不存在时也对哑哈希
做一次 bcrypt，避免用响应时间探测用户名是否存在。
"""

from __future__ import annotations

import hmac
import json
from dataclasses import dataclass
from datetime import datetime

import bcrypt
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import PERMISSION_CODES, AuthError, AuthUser, create_token
from app.db.session import Base
from app.models.local_user import LocalUser
from app.services.login_throttle import login_throttle

BOOTSTRAP_MISSING = (
    "账号尚未初始化：请在 backend/.env 设置 AUTH_BOOTSTRAP_ADMIN_PASSWORD 后重启，"
    "系统将自动创建初始 admin 账号"
)

MIN_PASSWORD_LENGTH = 8

ROLES = ("admin", "viewer")

# 存量库 ALTER 迁移：列名 → 列定义。permissions 的默认值让既有 viewer（玩家）
# 保留下载权限，行为不变；token_version 缺省 0 与已签发旧令牌（无 ver）一致。
_LEGACY_COLUMNS = {
    "permissions": "VARCHAR NOT NULL DEFAULT '[\"dist\"]'",
    "token_version": "INTEGER NOT NULL DEFAULT 0",
}

# 用户名不存在时用它走一次 bcrypt，抹平「账号不存在」与「密码错误」的耗时差
_DUMMY_HASH = "$2b$12$d8w8IX7ckd6mc78/c16UU.GTSlMH3v5Nnk1GjO5MOZAVEor14wtt."


class AuthServiceError(Exception):
    """登录/账号管理失败（用户可见，API 层转 4xx）。"""


class AccountNotFoundError(AuthServiceError):
    """按 ID 未找到本地账号（API 层转 404）。"""


@dataclass
class LocalAccount:
    """本地账号摘要（不含密码哈希，供 API 响应）。"""

    account_id: int
    username: str
    role: str
    permissions: list[str]
    created_at: datetime
    last_login_at: datetime | None


def _ensure_local_table(db: Session) -> None:
    """确保 local_user 表存在；存量库缺列时 ALTER 补齐（幂等）。

    无迁移框架，靠 create_all（新库）+ PRAGMA 探测（旧库）双路径；列默认值见
    _LEGACY_COLUMNS。
    """
    engine = db.get_bind()
    Base.metadata.create_all(bind=engine, tables=[LocalUser.__table__])
    columns = {row[1] for row in db.execute(text("PRAGMA table_info(local_user)")).fetchall()}
    for name, definition in _LEGACY_COLUMNS.items():
        if name not in columns:
            db.execute(text(f"ALTER TABLE local_user ADD COLUMN {name} {definition}"))
    if not columns >= set(_LEGACY_COLUMNS):
        db.commit()


def _parse_permissions(raw: str | None) -> list[str]:
    """解析权限 JSON；未知码过滤，坏值回退空集。"""
    try:
        values = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(values, list):
        return []
    known = set(PERMISSION_CODES)
    return sorted({v for v in values if isinstance(v, str) and v in known})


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


def _find_user(db: Session, username: str) -> LocalUser | None:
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
    permissions: list[str] | None = None,
) -> LocalUser:
    now = datetime.now()
    user = LocalUser(
        username=username,
        password_hash=_hash_password(password),
        role=role,
        permissions=json.dumps(_validate_permissions(permissions or [])),
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    return user


def _validate_permissions(permissions: list[str]) -> list[str]:
    """权限码校验 + 去重排序；admin 的权限集合同样存储（使用时被忽略）。"""
    unknown = [p for p in permissions if p not in PERMISSION_CODES]
    if unknown:
        raise AuthServiceError(
            f"权限无效：{'、'.join(unknown)}（可选 {'/'.join(PERMISSION_CODES)}）"
        )
    return sorted(set(permissions))


def login(db: Session, username: str, password: str) -> tuple[str, AuthUser]:
    """系统账号登录，成功返回 (JWT, 当前用户)。

    失败抛 AuthServiceError（账号或密码错误 / 未初始化）、LoginThrottledError（限流）
    或 AuthError（JWT 密钥未配置）。
    """
    login_throttle.check(username)
    ensure_bootstrapped(db)
    if not db.query(func.count(LocalUser.id)).scalar():
        raise AuthServiceError(BOOTSTRAP_MISSING)
    if not settings.auth_jwt_secret:
        raise AuthError("AUTH_JWT_SECRET 未配置：请在 backend/.env 设置后重启")
    user = _find_user(db, username)
    # 用户名不存在时也对哑哈希走一次 bcrypt，抹平两种失败的耗时差
    password_ok = _verify_password(password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not password_ok:
        login_throttle.record_failure(username)
        raise AuthServiceError("账号或密码错误")
    login_throttle.reset(username)
    user.last_login_at = datetime.now()
    db.commit()
    permissions = frozenset(_parse_permissions(user.permissions))
    token_version = int(user.token_version or 0)
    token = create_token(user.id, user.username, user.role, permissions, token_version)
    return token, AuthUser(
        account_id=user.id,
        username=user.username,
        role=user.role,
        permissions=permissions,
        token_version=token_version,
    )


def _revoke_tokens(user: LocalUser) -> None:
    """递增令牌版本：该账号已签发的全部令牌立即失效。"""
    user.token_version = int(user.token_version or 0) + 1
    user.updated_at = datetime.now()


def logout(db: Session, account_id: int) -> None:
    """登出：吊销该账号全部已签发令牌（含其他设备上的登录）。"""
    user = _get_user(db, account_id)
    _revoke_tokens(user)
    db.commit()


def verify_credentials(
    db: Session,
    username: str,
    password: str,
    delegation_key: str | None,
) -> dict[str, object] | None:
    """分发站委托验证：恒时比较委托密钥，验密成功返回用户摘要，失败返回 None。

    委托密钥未配置时一律拒绝（verify 端点整体禁用）；不更新 last_login_at。
    """
    expected = settings.auth_delegation_key
    if not expected or not delegation_key or not hmac.compare_digest(expected, delegation_key):
        return None
    user = _find_user(db, username)
    if user is None or not _verify_password(password, user.password_hash):
        return None
    return {
        "account_id": user.id,
        "username": user.username,
        "role": user.role,
    }


def _to_account(user: LocalUser) -> LocalAccount:
    return LocalAccount(
        account_id=user.id,
        username=user.username,
        role=user.role,
        permissions=_parse_permissions(user.permissions),
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


def _get_user(db: Session, account_id: int) -> LocalUser:
    user = db.query(LocalUser).filter(LocalUser.id == account_id).first()
    if user is None:
        raise AccountNotFoundError(f"账号不存在：{account_id}")
    return user


def list_users(db: Session, search: str = "", limit: int = 50) -> list[LocalAccount]:
    """列出本地账号（按 id 升序），支持用户名模糊过滤。"""
    query = db.query(LocalUser)
    if search:
        query = query.filter(LocalUser.username.ilike(f"%{search}%"))
    return [_to_account(u) for u in query.order_by(LocalUser.id).limit(limit).all()]


def create_user(
    db: Session,
    username: str,
    password: str,
    role: str,
    permissions: list[str] | None = None,
) -> LocalAccount:
    """创建本地账号：用户名唯一（大小写不敏感）、密码 ≥ 8 位、角色限定 admin/viewer。"""
    if role not in ROLES:
        raise AuthServiceError(f"角色无效：{role}（可选 {'/'.join(ROLES)}）")
    if not username.strip():
        raise AuthServiceError("用户名不能为空")
    _validate_new_password(password)
    _validate_permissions(permissions or [])
    if _find_user(db, username) is not None:
        raise AuthServiceError(f"用户名已存在：{username}")
    user = _create_user_row(
        db, username=username.strip(), password=password, role=role, permissions=permissions
    )
    return _to_account(user)


def set_permissions(db: Session, account_id: int, permissions: list[str]) -> LocalAccount:
    """修改账号查看权限（仅 admin 调用）；权限在 JWT 里，改完即吊销旧令牌。"""
    validated = _validate_permissions(permissions)
    user = _get_user(db, account_id)
    user.permissions = json.dumps(validated)
    _revoke_tokens(user)
    db.commit()
    return _to_account(user)


def set_role(db: Session, account_id: int, role: str, *, acting_username: str) -> LocalAccount:
    """修改账号角色（仅 admin 调用）；禁止修改自己的角色，改完即吊销旧令牌。"""
    if role not in ROLES:
        raise AuthServiceError(f"角色无效：{role}（可选 {'/'.join(ROLES)}）")
    user = _get_user(db, account_id)
    if user.username == acting_username:
        raise AuthServiceError("不能修改自己的角色")
    user.role = role
    _revoke_tokens(user)
    db.commit()
    return _to_account(user)


def reset_password(db: Session, account_id: int, new_password: str) -> LocalAccount:
    """管理员重置账号密码（无需旧密码）；重置后旧令牌全部失效。"""
    user = _get_user(db, account_id)
    _validate_new_password(new_password)
    user.password_hash = _hash_password(new_password)
    _revoke_tokens(user)
    db.commit()
    return _to_account(user)


def delete_user(db: Session, account_id: int, *, acting_username: str) -> None:
    """删除本地账号；禁止删除自己的账号。"""
    user = _get_user(db, account_id)
    if user.username == acting_username:
        raise AuthServiceError("不能删除自己的账号")
    db.delete(user)
    db.commit()


def change_own_password(db: Session, account_id: int, old_password: str, new_password: str) -> None:
    """本人改密：校验旧密码后写入新密码（bootstrap admin 的首次改密入口）。

    改完吊销该账号全部旧令牌（含当前会话），前端需用新密码重新登录。
    """
    user = _get_user(db, account_id)
    if not _verify_password(old_password, user.password_hash):
        raise AuthServiceError("旧密码错误")
    _validate_new_password(new_password)
    user.password_hash = _hash_password(new_password)
    _revoke_tokens(user)
    db.commit()
