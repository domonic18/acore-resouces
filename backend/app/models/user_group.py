"""用户组：查看权限预设（账号绑定一个用户组即获得该组权限）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class UserGroup(Base):
    """用户组定义；permissions 为 PERMISSION_CODES 子集的 JSON 数组。"""

    __tablename__ = "user_group"
    __table_args__ = (UniqueConstraint("name", name="uq_user_group_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    permissions: Mapped[str] = mapped_column(
        String, nullable=False, default="[]", server_default="[]"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
