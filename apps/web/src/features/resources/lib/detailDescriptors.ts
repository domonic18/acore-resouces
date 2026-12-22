import type { ResourceType } from "@/shared/types";
import { TIER_ORDER } from "@/shared/resourceTypes";
import {
  COSTUME_RAW_DATA_TABS,
  COSTUME_TYPES,
  DBC_TABS,
  ITEM_RAW_DATA_TABS,
  ITEM_TYPES,
  NPC_TYPES,
  PET_TYPES,
  type RawDataTab,
} from "./constants/resourceTypes";

export type BasicStringFieldKey =
  | "mount_type"
  | "star_rating"
  | "subtype"
  | "rarity"
  | "pet_type"
  | "npc_type"
  | "costume_type"
  | "item_type";

export type BasicFieldDescriptor =
  | {
      kind: "select";
      key: BasicStringFieldKey;
      label: string;
      options: readonly string[];
    }
  | { kind: "text"; key: "subtype" | "rarity"; label: string }
  | { kind: "features"; key: "special_features"; label: string };

export interface ResourceDetailDescriptor {
  /** 基础信息分区中按资源类型差异展示的字段 */
  basicFields: readonly BasicFieldDescriptor[];
  /** 明细数据分区可切换的原始表 / 参数块 */
  rawDataTabs: readonly RawDataTab[];
  /** 明细数据分区缺省激活的 tab */
  defaultRawDataTab: string;
  modelFolderPlaceholder?: string;
  /** 技能信息中决定移动速度字段的表单字段（仅坐骑按类型区分） */
  spellMovementField?: "mount_type";
}

const DEFAULT_RAW_DATA_TAB = "creature_display_info";

const RESOURCE_DETAIL_DESCRIPTORS: Record<ResourceType, ResourceDetailDescriptor> = {
  mount: {
    basicFields: [
      {
        kind: "select",
        key: "mount_type",
        label: "坐骑类型",
        options: ["飞行坐骑", "陆地坐骑", "水域坐骑"],
      },
      { kind: "select", key: "star_rating", label: "星级", options: TIER_ORDER },
      { kind: "text", key: "subtype", label: "子类型" },
      { kind: "features", key: "special_features", label: "特殊功能" },
    ],
    rawDataTabs: DBC_TABS,
    defaultRawDataTab: DEFAULT_RAW_DATA_TAB,
    spellMovementField: "mount_type",
  },
  pet: {
    basicFields: [
      { kind: "select", key: "pet_type", label: "宠物分类", options: PET_TYPES },
      { kind: "text", key: "subtype", label: "细分" },
      { kind: "text", key: "rarity", label: "稀有度" },
    ],
    rawDataTabs: DBC_TABS,
    defaultRawDataTab: DEFAULT_RAW_DATA_TAB,
  },
  npc: {
    basicFields: [
      { kind: "select", key: "npc_type", label: "生物类型", options: NPC_TYPES },
      { kind: "text", key: "subtype", label: "细分" },
      { kind: "text", key: "rarity", label: "稀有度" },
    ],
    rawDataTabs: DBC_TABS,
    defaultRawDataTab: DEFAULT_RAW_DATA_TAB,
  },
  costume: {
    basicFields: [
      { kind: "select", key: "costume_type", label: "变装分类", options: COSTUME_TYPES },
    ],
    rawDataTabs: COSTUME_RAW_DATA_TABS,
    defaultRawDataTab: "costume",
    modelFolderPlaceholder: "原生 display 款无模型目录",
  },
  item: {
    basicFields: [{ kind: "select", key: "item_type", label: "物品分类", options: ITEM_TYPES }],
    rawDataTabs: ITEM_RAW_DATA_TABS,
    defaultRawDataTab: "item_template",
    modelFolderPlaceholder: "物品无模型目录",
  },
};

export function getResourceDetailDescriptor(type: ResourceType): ResourceDetailDescriptor {
  return RESOURCE_DETAIL_DESCRIPTORS[type];
}
