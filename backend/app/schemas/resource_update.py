"""资源字段更新请求模型。

REST API 与服务层共用的 DTO：字段集与「部分更新」语义（未传字段不改动）
保持一致，资源类型相关的字段由服务层按 resource.type 门控写入。
"""

from __future__ import annotations

from pydantic import BaseModel

from app.schemas.dbc import CreatureDisplayInfo, CreatureModelData, Item, Spell
from app.schemas.item import AcquisitionChannel, LootContent
from app.schemas.resource import AddedStatus, DebugStatus
from app.schemas.sql import CreatureTemplate, ItemTemplate
from app.schemas.vehicle import VehicleConfig


class IconUpdateRequest(BaseModel):
    """图标字段更新：按图标名反查 icon_id / display_id 并写回。"""

    icon_name: str


class DropUpdate(BaseModel):
    """掉落挂点（副本 / Boss / 掉率 / lootid 回填开关）。"""

    entry: int | None = None
    instance: str | None = None
    boss: str | None = None
    rate: float | None = None
    set_lootid: bool | None = None


class CostumeUpdate(BaseModel):
    """变装参数（display / 音效 / 体型 / 时长 / 冷却）。"""

    display_id: int | None = None
    sound_id: int | None = None
    scale: float | None = None
    duration: int | None = None
    cooldown: int | None = None


class VendorUpdate(BaseModel):
    """商人货架（npc_entry / 商栈币档位 extended_cost，0 = 金币直售）。"""

    npc_entry: int | None = None
    extended_cost: int | None = None


class ResourceUpdateRequest(BaseModel):
    """资源部分更新请求；未传（None）的字段保持现值。"""

    name: str | None = None
    icon_name: str | None = None
    spell_icon_name: str | None = None
    spell_wowhead_url: str | None = None
    item_wowhead_url: str | None = None
    notes: str | None = None
    mount_type: str | None = None
    star_rating: str | None = None
    subtype: str | None = None
    special_features: list[str] | None = None
    vehicle: VehicleConfig | None = None
    rarity: str | None = None
    pet_type: str | None = None
    npc_type: str | None = None
    costume_type: str | None = None
    costume: CostumeUpdate | None = None
    vendor: VendorUpdate | None = None
    item_type: str | None = None
    external_sql_owner: str | None = None
    acquisition: list[AcquisitionChannel] | None = None
    contents: list[LootContent] | None = None
    tags: list[str] | None = None
    drop: DropUpdate | None = None
    dbc_item: Item | None = None
    dbc_spell: Spell | None = None
    dbc_creature_model_data: CreatureModelData | None = None
    dbc_creature_display_info: CreatureDisplayInfo | None = None
    db_item_template: ItemTemplate | None = None
    db_creature_template: CreatureTemplate | None = None
    debug_status: DebugStatus | None = None
    added_status: AddedStatus | None = None
