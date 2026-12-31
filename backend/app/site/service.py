"""站点级配置服务：值存 SQLite（单一真相源），代码与环境变量都不提供默认值。"""

from __future__ import annotations

from typing import cast

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.session import Base
from app.models.site_config import SiteConfig
from app.schemas.site_config import SiteConfigUpdateRequest


def _ensure_table(db: Session) -> None:
    """确保 site_config 表存在（与 ai_config 同口径：首次访问即建表，测试可注入临时库）。"""
    engine = cast("Engine", db.get_bind())
    Base.metadata.create_all(bind=engine, tables=[SiteConfig.__table__])


def get_row(db: Session) -> SiteConfig | None:
    """读取单行配置（id=1）；未保存过返回 None。"""
    _ensure_table(db)
    return db.get(SiteConfig, 1)


def wowdb_base_url(db: Session) -> str | None:
    """下发给前端的数据库站根地址；未配置返回 None（前端不出掉落来源跳转链接）。"""
    row = get_row(db)
    if row is None:
        return None
    value = str(row.wowdb_base_url or "").strip().rstrip("/")
    return value or None


def upsert(db: Session, payload: SiteConfigUpdateRequest) -> SiteConfig:
    """保存配置（整行覆盖；当前仅数据库站地址一项）。"""
    _ensure_table(db)
    row = db.get(SiteConfig, 1)
    if row is None:
        row = SiteConfig(id=1)
        db.add(row)
    row.wowdb_base_url = payload.wowdb_base_url  # type: ignore[assignment]
    db.commit()
    db.refresh(row)
    return row
