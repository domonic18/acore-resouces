"""本系统账号（账号中心唯一用户表，分发站经 /api/auth/verify 委托使用）。

来源两类：本地管理员账号（bcrypt 密码，应急后门）与 lokta 主站 SSO 账号
（按 portal_user_id 关联、无本地密码）。查看权限不存本表，由 group_id 指向的
用户组预设决定；admin 隐式全量。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class LocalUser(Base):
    """独立账号体系的用户；password_hash 为 bcrypt 哈希，主站账号为空串。"""

    __tablename__ = "local_user"
    __table_args__ = (
        UniqueConstraint("username", name="uq_local_user_username"),
        Index("uq_local_user_portal_user_id", "portal_user_id", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String, nullable=False)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)  # 'admin' | 'viewer'
    # 绑定的用户组（user_group.id）；未分组即无任何查看权限
    group_id: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    # lokta 主站用户 ID（SSO 账号）；本地管理员账号为 NULL
    portal_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    # 令牌版本：登出 / 改密 / 改角色时递增，旧 JWT 的 ver 对不上即失效
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
