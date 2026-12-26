"""Pydantic 模型门面：资源真相源结构、DBC/SQL 记录与补丁计划模型的统一出口。"""

from app.schemas.dbc import (
    CreatureDisplayInfo,
    CreatureModelData,
    DbcRecord,
    Item,
    Spell,
)
from app.schemas.drop import DropInfo, DropSpot
from app.schemas.patch import (
    DbcPlan,
    DbcPlanFile,
    DbcPlanOperation,
    PatchArtifacts,
    PatchJobManifest,
    PatchJobStatus,
    SqlPlan,
    SqlPlanTable,
)
from app.schemas.resource import (
    DbcInfo,
    DbInfo,
    Mount,
    Npc,
    OfficialDbInfo,
    Pet,
    Resource,
    ResourceBase,
    ResourceUnion,
)
from app.schemas.sql import (
    CreatureModelInfo,
    CreatureTemplate,
    ItemTemplate,
    SqlRecord,
)

__all__ = [
    "CreatureDisplayInfo",
    "CreatureModelData",
    "CreatureModelInfo",
    "CreatureTemplate",
    "DbInfo",
    "DbcInfo",
    "DbcPlan",
    "DbcPlanFile",
    "DbcPlanOperation",
    "DbcRecord",
    "DropInfo",
    "DropSpot",
    "Item",
    "ItemTemplate",
    "Mount",
    "Npc",
    "OfficialDbInfo",
    "PatchArtifacts",
    "PatchJobManifest",
    "PatchJobStatus",
    "Pet",
    "Resource",
    "ResourceBase",
    "ResourceUnion",
    "Spell",
    "SqlPlan",
    "SqlPlanTable",
    "SqlRecord",
]
