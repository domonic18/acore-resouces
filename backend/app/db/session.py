"""SQLAlchemy 引擎与会话：YAML 同步到 SQLite 的运行时查询缓存（非真相源）。"""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.core.config import settings

engine = create_engine(settings.db_url, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """FastAPI 依赖：请求内会话，结束即关闭。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
