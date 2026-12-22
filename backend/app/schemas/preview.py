"""预览 API 响应模型（/api/preview/model）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

PreviewResourceType = Literal["mount", "pet", "npc", "costume", "item"]


class M2TextureOut(BaseModel):
    """M2 贴图表的一条记录（type 0 为硬编码文件名，11/12/13 为替换槽）。"""

    type: int
    flags: int
    filename: str


class M2SkinFileOut(BaseModel):
    """模型目录下的一个 .skin 文件摘要。"""

    model_config = ConfigDict(extra="allow")

    file: str
    submeshes_count: int


class M2MetadataOut(BaseModel):
    """M2 头部元数据（解析失败时为部分结果，``partial`` 标记）。"""

    version: int
    name: str
    file_size: int
    vertices_count: int | None = None
    animations_count: int | None = None
    textures_count: int | None = None
    geosets_count: int
    partial: bool
    partial_reason: str | None = None
    textures: list[M2TextureOut] = []
    texture_lookups: list[int] = []
    skin_files: list[M2SkinFileOut] = []


class CompositeLayerOut(BaseModel):
    """合成贴图的一层：源 .blp（项目根相对路径）与它在画布上的落位（像素，左上原点）。"""

    path: str
    x: int
    y: int
    width: int
    height: int


class TextureSlotOut(BaseModel):
    """玩家种族模型贴图类型槽（1 身体 / 2 面部 / 6 头发 / 7 胡须 / 8 内衣）的合成配方。

    前端用 ``GET /api/preview/composite?w=&h=&layer=path@x,y,width,height`` 取合成图；
    ``layers`` 为空表示全透明画布（光头 / 无胡须）。
    """

    texture_type: int
    width: int
    height: int
    layers: list[CompositeLayerOut] = []


class ModelPreviewOut(BaseModel):
    """前端原生 M2 渲染所需的模型元数据与文件清单。

    路由以 ``exclude_unset`` 序列化：``main_m2`` 仅在找到 .m2 时存在，
    ``message`` 仅 ``not_found`` 时存在，``texture_variations`` 仅资源级
    预览（``/api/preview/resource/...``）提供（三个替换槽，未配置为空字符串），
    ``texture_slots`` 仅玩家种族模型且 CharSections 层文件已就位时提供。
    """

    model_folder: str
    resource_type: PreviewResourceType
    status: Literal["available", "skin_missing", "not_found"]
    m2_files: list[str]
    main_m2: str | None = None
    skin_files: list[str]
    blp_files: list[str]
    anim_files: list[str]
    metadata: M2MetadataOut | None
    message: str | None = None
    texture_variations: list[str] = []
    texture_slots: list[TextureSlotOut] = []
