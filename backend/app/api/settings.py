"""系统设置 API：AI 服务配置与站点级配置（数据库站地址等，值存 SQLite）。"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.ai import service
from app.api.deps import get_db
from app.schemas.ai_config import AiConfigOut, AiConfigTestOut, AiConfigUpdateRequest
from app.schemas.site_config import SiteConfigOut, SiteConfigUpdateRequest
from app.site import service as site_service

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/site-config", response_model=SiteConfigOut)
def read_site_config(db: Session = Depends(get_db)) -> SiteConfigOut:
    """读取站点级配置（数据库站地址；未配置回空串）。"""
    return SiteConfigOut(wowdb_base_url=site_service.wowdb_base_url(db) or "")


@router.put("/site-config", response_model=SiteConfigOut)
def update_site_config(
    payload: SiteConfigUpdateRequest, db: Session = Depends(get_db)
) -> SiteConfigOut:
    """保存站点级配置；写操作由 AuthMiddleware 统一限管理员，留空 = 不接入该站。"""
    row = site_service.upsert(db, payload)
    return SiteConfigOut(wowdb_base_url=str(row.wowdb_base_url or ""))


@router.get("/ai-config", response_model=AiConfigOut)
def read_ai_config(db: Session = Depends(get_db)) -> AiConfigOut:
    """读取 AI 服务配置（密钥脱敏回显）。"""
    return service.to_response(service.get_row(db))


@router.put("/ai-config", response_model=AiConfigOut)
def update_ai_config(payload: AiConfigUpdateRequest, db: Session = Depends(get_db)) -> AiConfigOut:
    """保存 AI 服务配置；api_key 留空表示保持不变。"""
    row = service.upsert(db, payload)
    return service.to_response(row)


@router.post("/ai-config/test", response_model=AiConfigTestOut)
def test_ai_config(db: Session = Depends(get_db)) -> AiConfigTestOut:
    """用已保存配置做一次连通性测试（max_tokens=1）。"""
    ok, err = service.test_connection(db)
    if not ok and err and err.startswith("尚未保存"):
        raise HTTPException(status_code=400, detail=err)
    return AiConfigTestOut(ok=ok, error=err, tested_at=datetime.now(UTC))
