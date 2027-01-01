"""变装资源的 YAML 字段模型：形态参数块与商人货架。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, model_validator

from app.schemas.field_normalize import normalize_dict_values

COSTUME_TYPES = [
    "人物",
    "天灾",
    "泰坦",
    "巨龙",
    "元素",
    "恶魔",
    "亡灵",
    "机械",
    "趣味",
]

COSTUME_ASSET_ROOTS = ("costumes", "npcs")


class CostumeParams(BaseModel):
    """变装参数：落 world 库 ``costume`` 表；时长 / 冷却单位秒，-1 = 回落模块 conf。"""

    display_id: int
    sound_id: int = 0
    scale: float = 1.0
    duration: int = 1800
    cooldown: int = 300

    @model_validator(mode="before")
    @classmethod
    def _normalize_unset_values(cls, data: Any) -> Any:
        return normalize_dict_values(data, cls) if isinstance(data, dict) else data


class VendorInfo(BaseModel):
    """商人货架：npc_vendor 行；extended_cost 省略 = 0 金币直售（价格取 BuyPrice）。"""

    npc_entry: int
    extended_cost: int | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_unset_values(cls, data: Any) -> Any:
        return normalize_dict_values(data, cls) if isinstance(data, dict) else data
