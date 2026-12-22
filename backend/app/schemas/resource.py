"""资源真相源的 Pydantic 结构：坐骑 / 小宠物 / NPC / 变装 / 物品的 YAML 字段、状态位与阶段推导。"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.costume import COSTUME_TYPES, CostumeParams, VendorInfo
from app.schemas.dbc import CreatureDisplayInfo, CreatureModelData, Spell
from app.schemas.dbc import Item as DbcItemRecord
from app.schemas.field_normalize import normalize_dict_values
from app.schemas.item import ITEM_TYPES, AcquisitionChannel, LootContent
from app.schemas.sql import CreatureModelInfo, CreatureTemplate, ItemTemplate
from app.schemas.vehicle import VehicleConfig


class DebugStatus(StrEnum):
    """客户端实测状态。"""

    PENDING = "pending"  # 待调试
    PASSED = "passed"  # 调试通过
    FAILED = "failed"  # 调试不通过


class AddedStatus(StrEnum):
    """补丁添加状态。"""

    NOT_ADDED = "not_added"  # 未添加
    TESTING = "testing"  # 测试添加：已进补丁包，仅供测试
    OFFICIAL = "official"  # 正式添加：随游戏补丁发布


DEBUG_STATUS_LABELS: dict[DebugStatus, str] = {
    DebugStatus.PENDING: "待调试",
    DebugStatus.PASSED: "调试通过",
    DebugStatus.FAILED: "调试不通过",
}

ADDED_STATUS_LABELS: dict[AddedStatus, str] = {
    AddedStatus.NOT_ADDED: "未添加",
    AddedStatus.TESTING: "测试添加",
    AddedStatus.OFFICIAL: "正式添加",
}

ResourceStage = Literal["candidate", "testing", "shipped", "retired", "eliminated"]

STAGE_LABELS: dict[ResourceStage, str] = {
    "candidate": "候选",
    "testing": "测试中",
    "shipped": "已上线",
    "retired": "已下架",
    "eliminated": "已淘汰",
}


class DropInfo(BaseModel):
    """掉落挂点：来源类型、生物/对象 entry、副本、Boss 与掉率。"""

    source: Literal["creature", "gameobject"] = "creature"
    entry: int | None = None
    instance: str | None = None
    boss: str | None = None
    rate: float | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_unset_values(cls, data: Any) -> Any:
        return normalize_dict_values(data, cls) if isinstance(data, dict) else data


class OfficialDbInfo(BaseModel):
    """官方数据对照：名称、图标与 Wowhead 链接（查不到的留空）。"""

    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    spell_icon_name: str | None = None
    icon_name: str | None = None
    spell_wowhead_url: str | None = None
    item_wowhead_url: str | None = None
    npc_wowhead_url: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_unset_values(cls, data: Any) -> Any:
        return normalize_dict_values(data, cls) if isinstance(data, dict) else data


class DbcInfo(BaseModel):
    """客户端 DBC 四件套：CreatureModelData / CreatureDisplayInfo / Spell / Item。"""

    creature_model_data: CreatureModelData = Field(
        default_factory=CreatureModelData,
    )
    creature_display_info: CreatureDisplayInfo = Field(
        default_factory=CreatureDisplayInfo,
    )
    spell: Spell = Field(default_factory=Spell)
    item: DbcItemRecord = Field(default_factory=DbcItemRecord)


class DbInfo(BaseModel):
    """服务端 world 库三件套：creature_template / creature_model_info / item_template。"""

    creature_template: CreatureTemplate = Field(default_factory=CreatureTemplate)
    creature_model_info: CreatureModelInfo = Field(
        default_factory=CreatureModelInfo,
    )
    item_template: ItemTemplate = Field(default_factory=ItemTemplate)


class ResourceBase(BaseModel):
    """四类资源共有的字段；子类以 resource_type 判别。"""

    id: int
    # 变装原生 display 款没有模型目录，Costume 覆写为可空
    model_folder: str
    preview_image: str | None = None
    debug_status: DebugStatus = DebugStatus.PENDING
    added_status: AddedStatus = AddedStatus.NOT_ADDED
    created_at: datetime | None = None
    updated_at: datetime | None = None
    notes: str | None = None
    tags: list[str] = Field(default_factory=list)
    drop: DropInfo = Field(default_factory=DropInfo)
    official_db: OfficialDbInfo = Field(default_factory=OfficialDbInfo)
    dbc: DbcInfo = Field(default_factory=DbcInfo)
    db: DbInfo = Field(default_factory=DbInfo)

    @property
    def debug_passed(self) -> bool:
        """是否调试通过（仅通过态为真；「调试不通过」不算通过）。"""
        return self.debug_status is DebugStatus.PASSED

    @property
    def file_slug(self) -> str:
        """YAML 文件名短名：默认模型目录名；无模型目录的类型在子类覆写。"""
        return self.model_folder

    @property
    def added(self) -> bool:
        """是否已进入补丁包（正式添加与测试添加都算）。"""
        return self.added_status is not AddedStatus.NOT_ADDED

    @property
    def in_lineup(self) -> bool:
        """是否在发布阵容：唯一发布门（调试通过 ∧ testing/official）。"""
        return self.debug_passed and self.added

    @property
    def stage(self) -> ResourceStage:
        """资源所处阶段的展示态；发布资格只看 in_lineup，不看本值。"""
        if self.added_status is AddedStatus.OFFICIAL:
            return "shipped"
        if self.added_status is AddedStatus.TESTING:
            return "testing"
        if self.debug_status is DebugStatus.PASSED:
            return "retired"
        if self.debug_status is DebugStatus.FAILED:
            return "eliminated"
        return "candidate"

    @property
    def stage_label(self) -> str:
        """阶段的中文标签。"""
        return STAGE_LABELS[self.stage]

    @field_validator("notes")
    @classmethod
    def _normalize_empty_notes(cls, value: str | None) -> str | None:
        return value or None


SPECIAL_FEATURES = [
    "三人骑乘",
    "双人骑乘",
    "自带商人",
    "自带拍卖行",
    "修理",
    "水面行走",
    "水下骑乘",
    "骑乘采集",
    "变色涂装",
]


class Mount(ResourceBase):
    """坐骑：类型 / 星级 / 特性标签与多人骑乘载具配置。"""

    resource_type: Literal["mount"] = "mount"
    mount_type: str | None = None
    star_rating: str | None = None
    subtype: str | None = None
    special_features: list[str] = Field(default_factory=list)
    vehicle: VehicleConfig | None = None

    @field_validator("special_features")
    @classmethod
    def _filter_unknown_features(cls, value: list[str]) -> list[str]:
        """只保留受控词表内的值，防止手改 YAML 写入任意功能标签。"""
        return [f for f in value if f in SPECIAL_FEATURES]


PET_TYPES = [
    "龙类",
    "走兽",
    "飞禽",
    "水生",
    "机械",
    "元素",
    "人形",
    "亡灵",
    "小动物",
    "异怪",
    "恶魔",
]


class Pet(ResourceBase):
    """小宠物：品质与物种类型。"""

    resource_type: Literal["pet"] = "pet"
    rarity: str | None = None
    pet_type: str | None = None
    subtype: str | None = None

    @field_validator("pet_type")
    @classmethod
    def _validate_pet_type(cls, value: str | None) -> str | None:
        """pet_type 为单值受控字段，词表外值直接报错以暴露手误。"""
        if value is None or value in PET_TYPES:
            return value
        raise ValueError(f"未知 pet_type: {value}，可选：{', '.join(PET_TYPES)}")


NPC_TYPES = [
    "野兽",
    "龙类",
    "恶魔",
    "元素",
    "巨人",
    "亡灵",
    "人形生物",
    "小动物",
    "机械",
    "未指定",
]


class Npc(ResourceBase):
    """NPC：品质与类型。"""

    resource_type: Literal["npc"] = "npc"
    rarity: str | None = None
    npc_type: str | None = None
    subtype: str | None = None

    @field_validator("npc_type")
    @classmethod
    def _validate_npc_type(cls, value: str | None) -> str | None:
        """npc_type 为单值受控字段，词表外值直接报错以暴露手误。"""
        if value is None or value in NPC_TYPES:
            return value
        raise ValueError(f"未知 npc_type: {value}，可选：{', '.join(NPC_TYPES)}")


class Costume(ResourceBase):
    """变装：伪装宝珠物品 + 形态参数 + 获取渠道（掉落 / 商人）；原生 display 时无模型目录。"""

    resource_type: Literal["costume"] = "costume"
    # 原生 display 款没有模型目录，覆写为可空；mypy 对可变属性覆写按不变量检查，故显式忽略
    model_folder: str | None = None  # type: ignore[assignment]
    # ASCII 短名：模块 SQL 目录 updates/costumes/{id:04d}_{slug} 用；缺省回落模型目录名 / 目标名
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]*$")
    costume_type: str | None = None
    asset_root: Literal["costumes", "npcs"] = "costumes"
    costume: CostumeParams
    vendor: VendorInfo | None = None

    @field_validator("costume_type")
    @classmethod
    def _validate_costume_type(cls, value: str | None) -> str | None:
        """costume_type 为单值受控字段，词表外值直接报错以暴露手误。"""
        if value is None or value in COSTUME_TYPES:
            return value
        raise ValueError(f"未知 costume_type: {value}，可选：{', '.join(COSTUME_TYPES)}")

    @model_validator(mode="after")
    def _npcs_root_requires_model_folder(self) -> Costume:
        """复用 NPC 资源库模型必须指明模型目录。"""
        if self.asset_root == "npcs" and not self.model_folder:
            raise ValueError("asset_root: npcs 必须同时填写 model_folder")
        return self

    @property
    def has_model(self) -> bool:
        """是否自带模型（需要 CMD/CDI 自定义行、资产闭包与 MPQ 打包）；原生 display 为假。"""
        return self.model_folder is not None

    @property
    def file_slug(self) -> str:
        """YAML 文件名短名：slug → 模型目录 → 目标名 → costume{id}。"""
        return self.slug or self.model_folder or self.official_db.name or f"costume{self.id:04d}"


class Item(ResourceBase):
    """物品：独立功能物品的元数据（docs/arch/09 §三）。

    没有模型目录；获取渠道与容器内容物在发布链落服务端 SQL，
    ``external_sql_owner`` 非空表示 SQL 由外部模块维护、系统只管理元数据。
    """

    resource_type: Literal["item"] = "item"
    # 物品没有模型目录，覆写为可空且恒为空；mypy 对可变属性覆写按不变量检查，故显式忽略
    model_folder: str | None = None  # type: ignore[assignment]
    # ASCII 短名：文件名与 SQL 目录 updates/items/{id:04d}_{slug} 用；缺省回落物品名 / 编号
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]*$")
    item_type: str | None = None
    external_sql_owner: str | None = None
    acquisition: list[AcquisitionChannel] = Field(default_factory=list)
    contents: list[LootContent] = Field(default_factory=list)

    @field_validator("item_type")
    @classmethod
    def _validate_item_type(cls, value: str | None) -> str | None:
        """item_type 为单值受控字段，词表外值直接报错以暴露手误。"""
        if value is None or value in ITEM_TYPES:
            return value
        raise ValueError(f"未知 item_type: {value}，可选：{', '.join(ITEM_TYPES)}")

    @model_validator(mode="after")
    def _no_model_folder(self) -> Item:
        """物品没有模型目录，model_folder 恒为空。"""
        if self.model_folder is not None:
            raise ValueError("物品没有模型目录，model_folder 必须为空")
        return self

    @property
    def file_slug(self) -> str:
        """YAML 文件名短名：slug → 物品名 → item{id}。"""
        return self.slug or self.official_db.name or f"item{self.id:04d}"


Resource = Annotated[Mount | Pet | Npc | Costume | Item, Field(discriminator="resource_type")]


ResourceUnion = Mount | Pet | Npc | Costume | Item  # 仍需 plain union 的函数注解
