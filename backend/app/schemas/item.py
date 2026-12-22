"""物品资源的 YAML 字段模型：获取渠道与容器内容物（docs/arch/09 §三）。"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.field_normalize import drop_unset_values

ITEM_TYPES = [
    "消耗品",
    "容器",
    "货币",
    "凭证",
    "其他",
]


class _ChannelModel(BaseModel):
    """渠道 / 内容物条目的公共行为：None / 空串键视为未设置，回落默认值。"""

    @model_validator(mode="before")
    @classmethod
    def _drop_unset_values(cls, data: Any) -> Any:
        return drop_unset_values(data)


class LootAcquisition(_ChannelModel):
    """掉落渠道：落对应 ``*_loot_template`` 行 (Entry=entry, Item=物品)。

    rate 为小数（0.03 = 3%），导出时乘 100 作为 Chance；instance / boss 仅展示用。
    """

    channel: Literal["loot"]
    source: Literal["creature", "gameobject"] = "creature"
    entry: int
    instance: str | None = None
    boss: str | None = None
    rate: float
    min_count: int = 1
    max_count: int = 1
    loot_mode: int = 1


class QuestRewardAcquisition(_ChannelModel):
    """任务奖励渠道：挂到 ``quest_template`` 的 RewardItem{slot} 槽位。

    ``detach`` 为真表示「卸下」：导出时把仍是本物品的该槽清零（退役外部模块的误挂接）。
    """

    channel: Literal["quest_reward"]
    quest_id: int
    slot: int = Field(ge=1, le=4)
    count: int = 1
    detach: bool = False
    note: str | None = None


class VendorAcquisition(_ChannelModel):
    """商人货架渠道：落 ``npc_vendor`` 行 (entry, item, ExtendedCost)，口径同变装 VendorInfo。"""

    channel: Literal["vendor"]
    npc_entry: int
    extended_cost: int = 0
    maxcount: int = 0
    incrtime: int = 0


class ScriptAcquisition(_ChannelModel):
    """脚本发放渠道：无 SQL，由外部模块脚本发放（仅记录）。"""

    channel: Literal["script"]
    module: str
    note: str | None = None


AcquisitionChannel = Annotated[
    LootAcquisition | QuestRewardAcquisition | VendorAcquisition | ScriptAcquisition,
    Field(discriminator="channel"),
]


class LootContent(_ChannelModel):
    """容器内容物：落 ``item_loot_template`` 行（Entry = 本物品，Item = 内容物 entry）。"""

    item: int
    chance: float
    min_count: int = 1
    max_count: int = 1
    group_id: int = 0
    loot_mode: int = 1
