"""Pydantic 模型门面：资源真相源结构、DBC/SQL 记录与补丁计划模型的统一出口。"""

from app.schemas.dbc import (
    CreatureDisplayInfo,
    CreatureModelData,
    DBCRecord,
    Item,
    Spell,
)
from app.schemas.patch import (
    DBCPlan,
    DBCPlanFile,
    DBCPlanOperation,
    PatchArtifacts,
    PatchJobManifest,
    PatchJobStatus,
    SQLPlan,
    SQLPlanTable,
)
from app.schemas.resource import (
    DbcInfo,
    DbInfo,
    DropInfo,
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
    SQLRecord,
)

__all__ = [
    "CreatureDisplayInfo",
    "CreatureModelData",
    "CreatureModelInfo",
    "CreatureTemplate",
    "DBCPlan",
    "DBCPlanFile",
    "DBCPlanOperation",
    "DBCRecord",
    "DbInfo",
    "DbcInfo",
    "DropInfo",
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
    "SQLPlan",
    "SQLPlanTable",
    "SQLRecord",
    "Spell",
]
