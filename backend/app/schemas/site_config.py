"""站点级配置的请求/响应模型。"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


def normalize_site_url(value: str) -> str:
    """站点根地址归一化：去空白与尾斜杠；空串 = 不接入。非法形式抛 ValueError。"""
    normalized = value.strip().rstrip("/")
    if not normalized:
        return ""
    if not normalized.startswith(("https://", "http://")) or any(ch.isspace() for ch in normalized):
        raise ValueError("站点地址须为 http(s) 根地址，或留空表示不接入")
    return normalized


class SiteConfigUpdateRequest(BaseModel):
    """更新站点级配置；数据库站地址留空 = 前端不出跳转链接。"""

    wowdb_base_url: str = Field(
        default="", description="游戏数据库站根地址（如 https://db.example.com）；留空 = 不接入"
    )

    @field_validator("wowdb_base_url")
    @classmethod
    def _normalize(cls, value: str) -> str:
        return normalize_site_url(value)


class SiteConfigOut(BaseModel):
    """站点级配置对外视图（无敏感字段，原样回显）。"""

    wowdb_base_url: str = ""
