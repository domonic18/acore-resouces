"""资源 API 响应模型（/api/resources*）：真相源模型 + 列表展示派生字段。

``name`` / ``in_lineup`` / ``stage`` / ``stage_label`` / ``duplicate_issues`` 只
存在于响应，不回写 YAML 真相源；``ResourceOut`` 以 ``resource_type`` 判别，
OpenAPI 生成对应的可辨识联合。
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, computed_field

from app.schemas.flow import DuplicateIssueOut
from app.schemas.patch import PreviewAssetFile
from app.schemas.resource import Costume, Item, Mount, Npc, Pet, ResourceBase, ResourceStage


class ResourceOutBase(ResourceBase):
    """资源响应公共部分：列表展示派生字段。"""

    duplicate_issues: list[DuplicateIssueOut] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def name(self) -> str:
        """展示名：官方名称，缺省回落模型目录名。"""
        return self.official_db.name or self.model_folder

    @computed_field  # type: ignore[prop-decorator]
    @property
    def in_lineup(self) -> bool:
        """是否在发布阵容。"""
        return super().in_lineup

    @computed_field  # type: ignore[prop-decorator]
    @property
    def stage(self) -> ResourceStage:
        """资源所处阶段的展示态。"""
        return super().stage

    @computed_field  # type: ignore[prop-decorator]
    @property
    def stage_label(self) -> str:
        """阶段的中文标签。"""
        return super().stage_label


class MountOut(Mount, ResourceOutBase):
    """坐骑响应。"""


class PetOut(Pet, ResourceOutBase):
    """小宠物响应。"""


class NpcOut(Npc, ResourceOutBase):
    """NPC 响应。"""


class CostumeOut(Costume, ResourceOutBase):
    """变装响应。"""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def name(self) -> str:
        """展示名：变装目标名（official_db.name），缺省回落目录名 / 资源编号。"""
        return self.official_db.name or self.model_folder or f"costume_{self.id:04d}"


class ItemOut(Item, ResourceOutBase):
    """物品响应。"""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def name(self) -> str:
        """展示名：official_db.name，缺省回落 item_template.name / 资源编号。"""
        return self.official_db.name or self.db.item_template.name or f"item_{self.id:04d}"


ResourceOutUnion = MountOut | PetOut | NpcOut | CostumeOut | ItemOut
ResourceOut = Annotated[ResourceOutUnion, Field(discriminator="resource_type")]


class ResourceListOut(BaseModel):
    """分页资源列表。"""

    total: int
    page: int
    page_size: int
    items: list[ResourceOut]


class ResourceAssetsOut(BaseModel):
    """资源文件树、贴图关联与图标；原生变装款映射到 native-{display_id} 目录。"""

    model_folder: str | None
    resource_dir: str
    exists: bool
    m2_files: list[PreviewAssetFile] = Field(default_factory=list)
    texture_files: list[PreviewAssetFile] = Field(default_factory=list)
    image_files: list[PreviewAssetFile] = Field(default_factory=list)
    icon_files: list[PreviewAssetFile] = Field(default_factory=list)
    matched_textures: list[PreviewAssetFile] = Field(default_factory=list)
    anim_files: list[PreviewAssetFile] = Field(default_factory=list)
