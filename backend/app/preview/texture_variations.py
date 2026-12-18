"""M2 贴图替换槽与 CreatureDisplayInfo 贴图变体字段的映射。

type 11/12/13 替换槽 ↔ TextureVariation_1/2/3：YAML 字段名、模型字段名与
DBC 列名按槽位序号一一对应（元组下标 + 1 = 槽位序号）。
"""

from __future__ import annotations

# M2 贴图类型 → CreatureDisplayInfo 的 TextureVariation 槽位序号
TEXTURE_VARIATION_SLOTS: dict[int, int] = {11: 1, 12: 2, 13: 3}
# CreatureDisplayInfo 模型上的贴图变体字段（元组下标 + 1 = 槽位序号）
TEXTURE_VARIATION_FIELDS: tuple[str, ...] = (
    "texture_variation_1",
    "texture_variation_2",
    "texture_variation_3",
)
# 同槽位在 DBC 里的列名（与 TEXTURE_VARIATION_FIELDS 一一对应）
TEXTURE_VARIATION_DBC_FIELDS: tuple[str, ...] = (
    "TextureVariation_1",
    "TextureVariation_2",
    "TextureVariation_3",
)
