"""站点级配置模型（单行，运行时可写）。"""

from __future__ import annotations

from sqlalchemy import Column, Integer, String

from app.db.session import Base


class SiteConfig(Base):
    """对外集成配置（数据库站地址等），service 层保证仅存在 id=1 一行。"""

    __tablename__ = "site_config"

    id = Column(Integer, primary_key=True)
    # 游戏数据库站根地址：资源页掉落来源（creature / gameobject entry）跳转；
    # 空 = 不下发给前端、不出跳转链接。值只在库内维护，代码与环境变量均无默认值
    wowdb_base_url = Column(String, nullable=True)
