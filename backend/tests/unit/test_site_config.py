"""站点级配置：值只存库（代码与环境变量均无默认值），读写与地址归一化。"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.schemas.site_config import SiteConfigUpdateRequest, normalize_site_url
from app.site import service


@pytest.fixture
def db(tmp_path: Path) -> Generator[Session, None, None]:
    engine = create_engine(f"sqlite:///{tmp_path / 'site_config.db'}")
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def test_unset_returns_none(db: Session) -> None:
    assert service.get_row(db) is None
    assert service.wowdb_base_url(db) is None


def test_upsert_round_trip_normalizes_and_clears(db: Session) -> None:
    service.upsert(db, SiteConfigUpdateRequest(wowdb_base_url=" https://db.example.com/ "))
    assert service.wowdb_base_url(db) == "https://db.example.com"
    # 留空 = 不接入：前端拿到 null，不出跳转链接
    service.upsert(db, SiteConfigUpdateRequest(wowdb_base_url=""))
    assert service.wowdb_base_url(db) is None


def test_upsert_keeps_single_row(db: Session) -> None:
    service.upsert(db, SiteConfigUpdateRequest(wowdb_base_url="https://db.example.com"))
    service.upsert(db, SiteConfigUpdateRequest(wowdb_base_url="https://db2.example.com"))
    row = service.get_row(db)
    assert row is not None and row.id == 1
    assert service.wowdb_base_url(db) == "https://db2.example.com"


@pytest.mark.parametrize(
    "value",
    ["db.example.com", "ftp://db.example.com", "https://db.example.com/a b"],
)
def test_invalid_url_rejected(value: str) -> None:
    with pytest.raises(ValidationError):
        SiteConfigUpdateRequest(wowdb_base_url=value)


def test_normalize_allows_empty_and_loopback_http() -> None:
    assert normalize_site_url("") == ""
    assert normalize_site_url("http://127.0.0.1:9000/") == "http://127.0.0.1:9000"


def test_settings_exposes_no_wowdb_default() -> None:
    """站点地址属业务配置：不入 pydantic settings，杜绝代码默认值与环境变量回潮。"""
    from app.core.config import settings

    assert not hasattr(settings, "wowdb_base_url")
