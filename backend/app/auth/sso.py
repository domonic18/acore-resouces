"""lokta 主站单点登录（SSO）：跳转授权、状态签名、断言校验与本地账号自动建号。

流程：`/sso/login` 生成一次性 state（签名 JWT + HttpOnly nonce Cookie）302 到主站
`/sso/authorize`；主站确认登录态后签发 60 秒短时断言 code 并 302 回
`/sso/callback`；本系统核对 state 与断言，按 portal_user_id 找到或自动创建本地
viewer 账号（未绑定用户组即无查看权限，待管理员在「账号权限」页配置），签发本
系统 JWT 后带 `#token` 片段跳前端。三项配置齐全 SSO 才启用，缺省整体禁用。
"""

from __future__ import annotations

import hmac
import secrets
import time
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlencode, urlsplit

import jwt
from sqlalchemy.orm import Session

from app.auth import service
from app.core.config import settings
from app.models.local_user import LocalUser

STATE_COOKIE = "acore_sso_state"
STATE_TTL_SECONDS = 600
ASSERTION_AUDIENCE = "acore-resources"
ASSERTION_ISSUER = "acore-portal"
_MAX_NEXT_LENGTH = 512
_MAX_USERNAME_LENGTH = 32
_MIN_PRINTABLE_ORD = 32


class SsoError(Exception):
    """SSO 流程失败；code 会作为前端 `sso_error` 查询参数回传。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class SsoConfig:
    """SSO 运行配置（环境变量派生）。"""

    portal_url: str
    shared_secret: str
    redirect_uri: str
    frontend_url: str


@dataclass(frozen=True)
class SsoIdentity:
    """主站断言中的用户身份。"""

    portal_user_id: int
    username: str


def sso_config() -> SsoConfig | None:
    """读取 SSO 配置；主站地址 / 共享密钥 / 回调地址任一缺失即视为禁用。"""
    portal_url = settings.auth_sso_portal_url.strip().rstrip("/")
    secret = settings.auth_sso_shared_secret
    redirect_uri = settings.auth_sso_redirect_uri.strip()
    if not (portal_url and secret and redirect_uri):
        return None
    frontend_url = settings.auth_sso_frontend_url.strip().rstrip("/")
    if not frontend_url:
        parts = urlsplit(redirect_uri)
        frontend_url = f"{parts.scheme}://{parts.netloc}"
    return SsoConfig(
        portal_url=portal_url,
        shared_secret=secret,
        redirect_uri=redirect_uri,
        frontend_url=frontend_url,
    )


def sso_enabled() -> bool:
    """SSO 是否已配置启用。"""
    return sso_config() is not None


def sanitize_next(next_path: str) -> str:
    """只接受站内相对路径（防开放重定向）；非法值回退 `/`。"""
    value = next_path.strip()
    if not value or len(value) > _MAX_NEXT_LENGTH:
        return "/"
    if not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/"
    if any(ord(ch) < _MIN_PRINTABLE_ORD for ch in value):
        return "/"
    return value


def build_login(config: SsoConfig, next_path: str) -> tuple[str, str]:
    """生成主站授权地址与 nonce；nonce 写入 HttpOnly Cookie 供回调核对。"""
    if not settings.auth_jwt_secret:
        raise SsoError("config", "AUTH_JWT_SECRET 未配置")
    nonce = secrets.token_urlsafe(24)
    now = int(time.time())
    state = jwt.encode(
        {
            "typ": "sso_state",
            "nonce": nonce,
            "next": sanitize_next(next_path),
            "iat": now,
            "exp": now + STATE_TTL_SECONDS,
        },
        settings.auth_jwt_secret,
        algorithm="HS256",
    )
    query = urlencode({"redirect_uri": config.redirect_uri, "state": state})
    return f"{config.portal_url}/sso/authorize?{query}", nonce


def verify_state(state: str, cookie_nonce: str | None) -> str:
    """校验 state JWT（验签+过期+类型）与 Cookie nonce（恒时比较），返回 next。"""
    if not settings.auth_jwt_secret:
        raise SsoError("config", "AUTH_JWT_SECRET 未配置")
    if not state or not cookie_nonce:
        raise SsoError("state", "登录状态校验失败，请重新登录")
    try:
        payload = jwt.decode(
            state,
            settings.auth_jwt_secret,
            algorithms=["HS256"],
            options={"require": ["exp"]},
        )
    except jwt.PyJWTError as exc:
        raise SsoError("state", "登录状态已过期，请重新登录") from exc
    nonce = payload.get("nonce")
    if payload.get("typ") != "sso_state" or not isinstance(nonce, str):
        raise SsoError("state", "登录状态校验失败，请重新登录")
    if not hmac.compare_digest(nonce, cookie_nonce):
        raise SsoError("state", "登录状态校验失败，请重新登录")
    next_value = payload.get("next")
    return sanitize_next(next_value if isinstance(next_value, str) else "/")


def verify_assertion(config: SsoConfig, code: str) -> SsoIdentity:
    """校验主站签发的一次性断言（HS256，aud/iss/exp 必验，token_use=sso）。"""
    if not code:
        raise SsoError("code", "缺少主站授权码，请重新登录")
    try:
        payload = jwt.decode(
            code,
            config.shared_secret,
            algorithms=["HS256"],
            audience=ASSERTION_AUDIENCE,
            issuer=ASSERTION_ISSUER,
            options={"require": ["exp", "aud", "iss", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise SsoError("code", "主站授权已失效，请重新登录") from exc
    if payload.get("token_use") != "sso":
        raise SsoError("code", "主站授权无效，请重新登录")
    try:
        portal_user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SsoError("code", "主站授权无效，请重新登录") from exc
    if portal_user_id <= 0:
        raise SsoError("code", "主站授权无效，请重新登录")
    raw_username = payload.get("username")
    username = raw_username.strip() if isinstance(raw_username, str) else ""
    if not username:
        username = f"lokta_{portal_user_id}"
    return SsoIdentity(portal_user_id=portal_user_id, username=username)


def find_or_create_portal_user(db: Session, identity: SsoIdentity) -> LocalUser:
    """按 portal_user_id 找本地账号；首次登录自动创建无权限 viewer（group_id=None）。"""
    service.ensure_bootstrapped(db)
    user = db.query(LocalUser).filter(LocalUser.portal_user_id == identity.portal_user_id).first()
    if user is not None:
        return user
    base = identity.username[:_MAX_USERNAME_LENGTH] or f"lokta_{identity.portal_user_id}"
    username = base
    if service.find_user(db, username) is not None:
        username = f"{base[:24]}_p{identity.portal_user_id}"
    now = datetime.now()
    user = LocalUser(
        username=username,
        password_hash="",
        role="viewer",
        group_id=None,
        portal_user_id=identity.portal_user_id,
        token_version=0,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def callback_redirect(config: SsoConfig, token: str, next_path: str) -> str:
    """成功跳转前端回调页：JWT 放 URL 片段，不进服务端访问日志。"""
    query = urlencode({"token": token, "next": sanitize_next(next_path)})
    return f"{config.frontend_url}/sso/callback#{query}"


def error_redirect(config: SsoConfig, code: str) -> str:
    """失败跳登录页本地表单并携带错误码（local=1 避免再次自动跳转）。"""
    query = urlencode({"local": "1", "sso_error": code})
    return f"{config.frontend_url}/login?{query}"
