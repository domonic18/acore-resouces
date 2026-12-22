export interface RawDataTab {
  key: string;
  label: string;
  source: "dbc" | "sql";
}

export const DBC_TABS: RawDataTab[] = [
  { key: "creature_display_info", label: "CreatureDisplayInfo", source: "dbc" },
  { key: "creature_model_data", label: "CreatureModelData", source: "dbc" },
  { key: "spell", label: "Spell", source: "dbc" },
  { key: "item", label: "Item", source: "dbc" },
  { key: "creature_template", label: "CreatureTemplate", source: "sql" },
  { key: "creature_model_info", label: "CreatureModelInfo", source: "sql" },
  { key: "item_template", label: "ItemTemplate", source: "sql" },
];

export const COSTUME_RAW_DATA_TABS: RawDataTab[] = [
  { key: "costume", label: "Costume", source: "sql" },
  { key: "item", label: "Item", source: "dbc" },
  { key: "item_template", label: "ItemTemplate", source: "sql" },
  { key: "creature_display_info", label: "CreatureDisplayInfo", source: "dbc" },
  { key: "creature_model_data", label: "CreatureModelData", source: "dbc" },
];

export const ITEM_RAW_DATA_TABS: RawDataTab[] = [
  { key: "item", label: "Item", source: "dbc" },
  { key: "item_template", label: "ItemTemplate", source: "sql" },
];

// 物品分类受控词表，与后端 backend/app/schemas/item.py 的 ITEM_TYPES 保持同步
export const ITEM_TYPES = ["消耗品", "容器", "货币", "凭证", "其他"];

// 宠物分类受控词表，与后端 backend/app/schemas/resource.py 的 PET_TYPES 保持同步
export const PET_TYPES = [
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
];

// 变装分类受控词表，与后端 backend/app/schemas/costume.py 的 COSTUME_TYPES 保持同步
export const COSTUME_TYPES = [
  "人物",
  "天灾",
  "泰坦",
  "巨龙",
  "元素",
  "恶魔",
  "亡灵",
  "机械",
  "趣味",
];

// NPC 生物类型受控词表，与后端 backend/app/schemas/resource.py 的 NPC_TYPES 保持同步
// 顺序对应 3.3.5 creature_template.type：野兽=1 … 机械=9，未指定=0
export const NPC_TYPES = [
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
];
