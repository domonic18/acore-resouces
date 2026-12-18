"""账号认证 API 的请求 / 响应模型（/api/auth*）。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """登录请求。"""

    username: str
    password: str


class LoginResponse(BaseModel):
    """登录成功：JWT 与账号概要。"""

    token: str
    account_id: int
    username: str
    role: str
    permissions: list[str]


class VerifyRequest(BaseModel):
    """委托验证：外部系统用同一套账号校验用户名密码。"""

    username: str
    password: str


class VerifyResponse(BaseModel):
    """委托验证结果；验密失败时只输出 ``valid``（路由以 exclude_unset 序列化）。"""

    valid: bool
    account_id: int | None = None
    username: str | None = None
    role: str | None = None


class MeOut(BaseModel):
    """当前登录用户信息（前端启动引导用）。"""

    account_id: int
    username: str
    role: str
    permissions: list[str]


class MessageOut(BaseModel):
    """只带一句提示的写操作响应。"""

    detail: str


class AccountResponse(BaseModel):
    """账号信息（不含密码哈希）。"""

    account_id: int
    username: str
    role: str
    permissions: list[str]
    created_at: datetime
    last_login_at: datetime | None


class AccountCreateRequest(BaseModel):
    """管理员创建账号。"""

    username: str
    password: str
    role: str
    permissions: list[str] = Field(default_factory=list)


class RoleUpdateRequest(BaseModel):
    """管理员改角色；生效后该账号已签发令牌全部失效。"""

    role: str


class PermissionsUpdateRequest(BaseModel):
    """管理员改 viewer 的查看权限（须为 PERMISSION_CODES 子集）。"""

    permissions: list[str]


class PasswordResetRequest(BaseModel):
    """管理员重置他人密码。"""

    password: str


class OwnPasswordChangeRequest(BaseModel):
    """登录用户改自己的密码（需校验旧密码）。"""

    old_password: str
    new_password: str
