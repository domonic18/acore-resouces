"""掉落挂点模型：资源 YAML ``drop`` 块（坐骑 / 变装 / 物品共用）。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.field_normalize import normalize_dict_values


class DropSpot(BaseModel):
    """单个掉落挂点：来源类型、生物/对象 entry、副本、Boss 与掉率。"""

    source: Literal["creature", "gameobject"] = "creature"
    entry: int | None = None
    instance: str | None = None
    boss: str | None = None
    rate: float | None = None
    # 生物 lootid = 0（没有尸体掉落表，如阵营首领）时回填 lootid = entry，掉落行才生效
    set_lootid: bool = False

    @model_validator(mode="before")
    @classmethod
    def _normalize_unset_values(cls, data: Any) -> Any:
        return normalize_dict_values(data, cls) if isinstance(data, dict) else data

    @model_validator(mode="after")
    def _set_lootid_requires_creature_entry(self) -> DropSpot:
        """set_lootid 只对 creature 来源且已填 entry 的挂点有意义。"""
        if self.set_lootid and (self.source != "creature" or not self.entry):
            raise ValueError("set_lootid 只对 source=creature 且已填 entry 的掉落挂点有效")
        return self


class DropInfo(DropSpot):
    """主掉落挂点；``additional`` 追加挂点（同一 Boss 多难度 entry 各挂一条，如 10N / 25N）。"""

    additional: list[DropSpot] = Field(default_factory=list)

    @model_validator(mode="after")
    def _additional_requires_entry(self) -> DropInfo:
        """追加挂点没有 entry 就生成不了 loot 行，直接报错暴露漏填。"""
        for index, spot in enumerate(self.additional, start=1):
            if not spot.entry:
                raise ValueError(f"additional 第 {index} 项缺少 entry")
        return self
