"""账号认证 API 的请求 / 响应模型（/api/auth*）。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """登录请求。"""

    username: str
    password: str


class LoginOut(BaseModel):
    """登录成功：JWT 与账号概要（含 wowdb_base_url，前端登录后免再拉 /me）。"""

    token: str
    account_id: int
    username: str
    role: str
    permissions: list[str]
    wowdb_base_url: str | None = None


class VerifyRequest(BaseModel):
    """委托验证：外部系统用同一套账号校验用户名密码。"""

    username: str
    password: str


class VerifyOut(BaseModel):
    """委托验证结果；验密失败时只输出 ``valid``（路由以 exclude_unset 序列化）。"""

    valid: bool
    account_id: int | None = None
    username: str | None = None
    role: str | None = None


class MeOut(BaseModel):
    """当前登录用户信息（前端启动引导用）；wowdb_base_url 为掉落来源跳转的站点根地址。"""

    account_id: int
    username: str
    role: str
    permissions: list[str]
    wowdb_base_url: str | None = None


class MessageOut(BaseModel):
    """只带一句提示的写操作响应。"""

    detail: str


class AccountOut(BaseModel):
    """账号信息（不含密码哈希）；permissions 为生效权限。"""

    account_id: int
    username: str
    role: str
    permissions: list[str]
    group_id: int | None
    group_name: str | None
    portal_user_id: int | None
    created_at: datetime
    last_login_at: datetime | None


class AccountCreateRequest(BaseModel):
    """管理员创建本地管理员账号（应急后门；普通账号走主站 SSO 自动建号）。"""

    username: str
    password: str


class RoleUpdateRequest(BaseModel):
    """管理员改角色；生效后该账号已签发令牌全部失效。"""

    role: str


class AccountGroupUpdateRequest(BaseModel):
    """管理员绑定账号的用户组；null 表示未分组（无查看权限）。"""

    group_id: int | None


class GroupOut(BaseModel):
    """用户组（查看权限预设）信息。"""

    group_id: int
    name: str
    permissions: list[str]
    member_count: int


class GroupCreateRequest(BaseModel):
    """管理员新建用户组。"""

    name: str
    permissions: list[str] = Field(default_factory=list)


class GroupUpdateRequest(BaseModel):
    """管理员修改用户组名称与权限。"""

    name: str
    permissions: list[str]


class SsoStatusOut(BaseModel):
    """前端探测 SSO 是否启用。"""

    enabled: bool


class PasswordResetRequest(BaseModel):
    """管理员重置他人密码。"""

    password: str


class OwnPasswordChangeRequest(BaseModel):
    """登录用户改自己的密码（需校验旧密码）。"""

    old_password: str
    new_password: str
