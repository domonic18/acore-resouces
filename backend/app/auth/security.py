"""JWT 签发/校验、全局鉴权中间件与 FastAPI 依赖。

中间件只拦 `/api/` 前缀：静态资源、SPA 回退与 /health 天然放行（登录页本身
是 SPA 的一部分）。规则：任何已登录用户可 GET；写操作（非 GET）仅 admin，
例外清单见 WRITE_EXEMPTS。

角色边界：admin 不受限；viewer 按生效权限（用户组预设的 dist/mount/pet/npc/costume）访问
对应前缀——`/api/auth*` 自助恒通，`/api/dist*`、`/api/resources/<type>*`、`/api/preview*`
（任一资源查看权限即可，图标/缩略图跨类型共用）按权限放行，其余一律 403。

令牌生命周期：JWT 带 `exp/iat`（`AUTH_JWT_EXPIRE_HOURS`，缺省 8 小时）与
`ver`（账号 token_version）。每个请求按 `sub` 回查账号：账号已删、角色或
token_version 变化即 401——登出、改密、改角色对已签发令牌立即生效；权限每次
请求从所属用户组实时解析，调整用户组立即生效。

浏览器 `<a href>` / `<img src>` 带不了 Authorization 头，只有 QUERY_TOKEN_PREFIXES
里的下载/图片路由接受 `?token=` 兜底（会进访问日志）；其余路径只认请求头，
避免令牌经日志、Referer 扩散到普通接口。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response

from app.auth.permissions import effective_permissions
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.local_user import LocalUser
from app.models.user_group import UserGroup

TOKEN_HEADER = "Authorization"
TOKEN_QUERY = "token"

# 资源查看权限码（与 PERMISSION_CODES 中的资源子集对应），viewer 按前缀路由
RESOURCE_PERM_CODES = ("mount", "pet", "npc", "costume", "item")

# 允许 ?token= 兜底鉴权的路由前缀（浏览器原生下载 / 图片链接）
QUERY_TOKEN_PREFIXES = (
    "/api/preview/",
    "/api/dist/download/",
    "/api/dist/debug/download",
    "/api/files/artifact/",
)

# 非 GET 但允许普通用户调用的端点（无状态查询类、本人自助操作）
WRITE_EXEMPTS: set[tuple[str, str]] = {
    ("POST", "/api/wowhead/search"),
    ("POST", "/api/settings/ai-config/test"),
    ("PUT", "/api/auth/me/password"),
    ("POST", "/api/auth/logout"),
}

PUBLIC_ENDPOINTS: set[tuple[str, str]] = {
    ("POST", "/api/auth/login"),
    # 分发站委托验证：路由内自校验 X-Delegation-Key
    ("POST", "/api/auth/verify"),
    # lokta 主站 SSO 跳转与回调（浏览器导航，无 Bearer 头；状态/断言内部自校验）
    ("GET", "/api/auth/sso/status"),
    ("GET", "/api/auth/sso/login"),
    ("GET", "/api/auth/sso/callback"),
}


@dataclass
class AuthUser:
    """已认证用户（从 JWT 解出，并已与账号库当前状态核对）。"""

    account_id: int
    username: str
    role: str  # 'admin' | 'viewer'
    permissions: frozenset[str] = field(default_factory=frozenset)
    token_version: int = 0

    @property
    def is_admin(self) -> bool:
        """是否管理员角色。"""
        return self.role == "admin"

    def has_perm(self, code: str) -> bool:
        """Admin 隐式全量；viewer 按 JWT 中的权限集合判断。"""
        return self.is_admin or code in self.permissions


class AuthError(Exception):
    """鉴权失败（中间件捕获后转 HTTP 响应）。"""


def create_token(
    account_id: int,
    username: str,
    role: str,
    permissions: frozenset[str],
    token_version: int = 0,
) -> str:
    """签发 JWT（含 exp/iat/ver）；密钥缺失直接抛配置错误，绝不回退默认密钥。"""
    if not settings.auth_jwt_secret:
        raise AuthError("AUTH_JWT_SECRET 未配置：请在 backend/.env 中设置后再登录")
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": str(account_id),
        "username": username,
        "role": role,
        "perms": sorted(permissions),
        "ver": int(token_version),
        "iat": now,
        "exp": now + settings.auth_jwt_expire_hours * 3600,
    }
    return jwt.encode(payload, settings.auth_jwt_secret, algorithm="HS256")


def decode_token(token: str) -> AuthUser:
    """校验并解析 JWT（含过期校验），失败抛 AuthError。"""
    if not settings.auth_jwt_secret:
        raise AuthError("AUTH_JWT_SECRET 未配置")
    try:
        payload = jwt.decode(
            token,
            settings.auth_jwt_secret,
            algorithms=["HS256"],
            options={"require": ["exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("登录已过期，请重新登录") from exc
    except jwt.PyJWTError as exc:
        raise AuthError(f"令牌无效：{exc}") from exc
    try:
        return AuthUser(
            account_id=int(payload["sub"]),
            username=str(payload["username"]),
            role=str(payload["role"]),
            permissions=frozenset(str(c) for c in payload.get("perms", [])),
            token_version=int(payload.get("ver", 0)),
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise AuthError("令牌载荷不完整") from exc


def load_account_state(account_id: int) -> tuple[str, int, frozenset[str]] | None:
    """回查账号库当前 (角色, token_version, 生效权限)；不存在或库不可用返回 None。

    权限按请求实时解析：admin 隐式全量，viewer 取所属用户组的权限预设（未分组为
    空）——调整用户组或绑定关系立即生效，无需吊销已签发令牌。
    """
    try:
        with SessionLocal() as db:
            row = (
                db.query(LocalUser.role, LocalUser.token_version, UserGroup.permissions)
                .outerjoin(UserGroup, LocalUser.group_id == UserGroup.id)
                .filter(LocalUser.id == account_id)
                .first()
            )
    except SQLAlchemyError:
        return None
    if row is None:
        return None
    role = str(row[0])
    return role, int(row[1]), frozenset(effective_permissions(role, row[2]))


def _bearer_from_request(request: Request) -> str | None:
    """优先 Authorization: Bearer 头；仅下载/图片路由接受 ?token= 查询参数兜底。"""
    header = request.headers.get(TOKEN_HEADER)
    if header and header.lower().startswith("bearer "):
        token = header[7:].strip()
        if token:
            return token
    if request.url.path.startswith(QUERY_TOKEN_PREFIXES):
        return request.query_params.get(TOKEN_QUERY) or None
    return None


def _viewer_permitted(user: AuthUser, path: str) -> bool:
    """Viewer 按权限访问对应前缀；admin 恒通（调用方已先判 is_admin 时不会走到这）。"""
    if path.startswith("/api/auth"):
        return True
    if path.startswith("/api/dist"):
        return user.has_perm("dist")
    for code in RESOURCE_PERM_CODES:
        if path.startswith(f"/api/resources/{code}"):
            return user.has_perm(code)
    # 图标/缩略图/M2 预览跨资源类型共用，任一资源查看权限即可
    if path.startswith("/api/preview"):
        return any(user.has_perm(code) for code in RESOURCE_PERM_CODES)
    return False


class AuthMiddleware(BaseHTTPMiddleware):
    """对 /api/* 强制登录；写操作仅 admin（豁免清单除外）；viewer 按权限路由。"""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """非 /api/、OPTIONS 与公开端点直接放行，其余请求先过鉴权守卫。"""
        if not request.url.path.startswith("/api/") or request.method == "OPTIONS":
            return await call_next(request)
        if (request.method, request.url.path) not in PUBLIC_ENDPOINTS:
            rejected = _reject_unauthorized(request)
            if rejected is not None:
                return rejected
        return await call_next(request)


def _reject_unauthorized(request: Request) -> JSONResponse | None:
    """鉴权守卫：不通过返回拒绝响应；通过则把用户挂到 request.state.user 并返回 None。"""
    token = _bearer_from_request(request)
    if not token:
        return JSONResponse({"detail": "未登录，请先登录"}, status_code=401)
    try:
        user = decode_token(token)
    except AuthError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=401)
    state = load_account_state(user.account_id)
    if state is None or state[:2] != (user.role, user.token_version):
        return JSONResponse({"detail": "登录已失效，请重新登录"}, status_code=401)
    user = AuthUser(
        account_id=user.account_id,
        username=user.username,
        role=user.role,
        permissions=state[2],
        token_version=user.token_version,
    )
    request.state.user = user
    if not user.is_admin and not _viewer_permitted(user, request.url.path):
        return JSONResponse({"detail": "权限不足：当前账号无权访问该内容"}, status_code=403)
    is_write = request.method != "GET"
    if is_write and (request.method, request.url.path) not in WRITE_EXEMPTS and not user.is_admin:
        return JSONResponse({"detail": "权限不足：仅管理员可执行写操作"}, status_code=403)
    return None


def get_current_user(request: Request) -> AuthUser:
    """路由依赖：取中间件解析出的当前用户。"""
    user: AuthUser | None = getattr(request.state, "user", None)
    if user is None:  # pragma: no cover - 中间件已保证
        raise HTTPException(status_code=401, detail="未登录")
    return user


def require_admin(user: AuthUser = Depends(get_current_user)) -> AuthUser:
    """路由依赖：要求管理员（用于 GET 型管理端点，写操作已由中间件拦截）。"""
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="权限不足：仅管理员可访问")
    return user
