"""鉴权域领域异常（独立模块避免 service / groups / sso 之间循环导入）。"""

from __future__ import annotations


class AuthServiceError(Exception):
    """登录/账号管理失败（用户可见，API 层转 4xx）。"""


class AccountNotFoundError(AuthServiceError):
    """按 ID 未找到本地账号（API 层转 404）。"""


class GroupNotFoundError(AuthServiceError):
    """按 ID 未找到用户组（API 层转 404）。"""
