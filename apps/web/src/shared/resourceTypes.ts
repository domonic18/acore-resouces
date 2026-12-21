import { z } from "zod";
import type { Resource, ResourceType, VehicleConfig } from "@/shared/types";

export type ResourceTypeFilter = ResourceType | "all";

/** 详情页分区 id：按资源类型配置在 RESOURCE_TYPE_REGISTRY.detailSections 内 */
export type ResourceDetailSectionId =
  | "basic"
  | "vehicle"
  | "model"
  | "display"
  | "item"
  | "spell"
  | "drop"
  | "vendor"
  | "costume"
  | "notes"
  | "relationships"
  | "rawdata";

export const DETAIL_SECTION_LABELS: Record<ResourceDetailSectionId, string> = {
  basic: "基础信息",
  vehicle: "载具配置",
  model: "模型数据",
  display: "显示信息",
  item: "物品信息",
  spell: "技能信息",
  drop: "掉落信息",
  vendor: "商人信息",
  costume: "变装参数",
  notes: "备注",
  relationships: "关联校验",
  rawdata: "明细数据",
};

export type ResourceCategoryField = "mount_type" | "pet_type" | "npc_type" | "costume_type";
export type ResourceTierField = "star_rating" | "rarity";

export interface ResourceTypeMeta {
  key: ResourceType;
  /** 单类型名称（页签 / 徽标兜底） */
  label: string;
  unofficialLabel: string;
  badgeClass: string;
  categoryField: ResourceCategoryField;
  categoryLabel: string;
  /** 筛选下拉空选项文案：「所有{categoryFilterLabel}」 */
  categoryFilterLabel: string;
  /** 星级/稀有度字段；变装无此维度，缺省 */
  tierField?: ResourceTierField;
  tierLabel?: string;
  detailSections: readonly ResourceDetailSectionId[];
  /** 特殊功能标签（载具、乘客等） */
  hasFeatures: boolean;
  hasVehicle: boolean;
  /** 物品速览列 / 物品信息分区 */
  hasItem: boolean;
  hasRequiredFields: boolean;
  /** 详情页流程步进器 + 补丁预检面板 */
  hasPatchFlow: boolean;
  /** 资源列表补丁任务状态列（任务映射按资源 ID 索引，仅坐骑） */
  hasPatchJobs: boolean;
}

export const RESOURCE_TYPE_REGISTRY: Record<ResourceType, ResourceTypeMeta> = {
  mount: {
    key: "mount",
    label: "坐骑",
    unofficialLabel: "非官方坐骑",
    badgeClass: "badge-blue",
    categoryField: "mount_type",
    categoryLabel: "坐骑类型",
    categoryFilterLabel: "类型",
    tierField: "star_rating",
    tierLabel: "星级",
    detailSections: [
      "basic",
      "vehicle",
      "model",
      "display",
      "item",
      "spell",
      "drop",
      "notes",
      "relationships",
      "rawdata",
    ],
    hasFeatures: true,
    hasVehicle: true,
    hasItem: true,
    hasRequiredFields: true,
    hasPatchFlow: true,
    hasPatchJobs: true,
  },
  pet: {
    key: "pet",
    label: "宠物",
    unofficialLabel: "非官方宠物",
    badgeClass: "badge-orange",
    categoryField: "pet_type",
    categoryLabel: "宠物分类",
    categoryFilterLabel: "分类",
    tierField: "rarity",
    tierLabel: "稀有度",
    detailSections: ["basic", "item", "spell", "drop", "notes", "relationships", "rawdata"],
    hasFeatures: false,
    hasVehicle: false,
    hasItem: true,
    hasRequiredFields: false,
    hasPatchFlow: false,
    hasPatchJobs: false,
  },
  npc: {
    key: "npc",
    label: "NPC",
    unofficialLabel: "非官方NPC",
    badgeClass: "badge-success",
    categoryField: "npc_type",
    categoryLabel: "生物类型",
    categoryFilterLabel: "分类",
    tierField: "rarity",
    tierLabel: "稀有度",
    detailSections: ["basic", "item", "spell", "drop", "notes", "relationships", "rawdata"],
    hasFeatures: false,
    hasVehicle: false,
    hasItem: false,
    hasRequiredFields: false,
    hasPatchFlow: false,
    hasPatchJobs: false,
  },
  costume: {
    key: "costume",
    label: "变装",
    unofficialLabel: "非官方变装",
    badgeClass: "badge-purple",
    categoryField: "costume_type",
    categoryLabel: "变装分类",
    categoryFilterLabel: "分类",
    detailSections: [
      "basic",
      "costume",
      "item",
      "drop",
      "vendor",
      "notes",
      "relationships",
      "rawdata",
    ],
    hasFeatures: false,
    hasVehicle: false,
    hasItem: true,
    hasRequiredFields: false,
    hasPatchFlow: true,
    hasPatchJobs: false,
  },
};

export const ALL_RESOURCE_TYPES: readonly ResourceType[] = ["mount", "pet", "npc", "costume"];

export function isResourceType(value: string): value is ResourceType {
  return (ALL_RESOURCE_TYPES as readonly string[]).includes(value);
}

/** 补丁流水线支持的资源类型（与后端 SUPPORTED_PATCH_RESOURCE_TYPES 对齐） */
export const PATCH_RESOURCE_TYPES = ["mount", "pet", "costume"] as const;
export type PatchResourceType = (typeof PATCH_RESOURCE_TYPES)[number];

export const resourceTypeFilterSchema = z.enum(["all", "mount", "pet", "npc", "costume"]);

export function parseResourceType(value: string | null): ResourceTypeFilter {
  const result = resourceTypeFilterSchema.safeParse(value);
  return result.success ? result.data : "all";
}

export function getResourceTypeMeta(type: ResourceTypeFilter): ResourceTypeMeta | null {
  return type === "all" ? null : RESOURCE_TYPE_REGISTRY[type];
}

export function getUnofficialLabel(type: ResourceTypeFilter): string {
  const meta = getResourceTypeMeta(type);
  return meta ? meta.unofficialLabel : "非官方";
}

export function resourceCategory(resource: Resource | undefined): string | null {
  if (!resource) return null;
  switch (resource.resource_type) {
    case "mount":
      return resource.mount_type ?? null;
    case "pet":
      return resource.pet_type ?? null;
    case "npc":
      return resource.npc_type ?? null;
    case "costume":
      return resource.costume_type ?? null;
  }
}

/** 星级/稀有度的规范顺序（一星 → 五星），下拉选项与按星级列排序共用 */
export const TIER_ORDER = ["一星", "二星", "三星", "四星", "五星"] as const;

/** 未知/空值排在最后 */
export function tierRank(value: string | null | undefined): number {
  const index = (TIER_ORDER as readonly string[]).indexOf(value ?? "");
  return index === -1 ? TIER_ORDER.length : index;
}

export function compareTier(a: string | null | undefined, b: string | null | undefined): number {
  const diff = tierRank(a) - tierRank(b);
  return diff !== 0 ? diff : (a ?? "").localeCompare(b ?? "");
}

export function resourceTier(resource: Resource | undefined): string | null {
  if (!resource) return null;
  if (resource.resource_type === "costume") return null;
  if (resource.resource_type === "mount") return resource.star_rating ?? null;
  return resource.rarity ?? null;
}

export function resourceFeatures(resource: Resource | undefined): string[] {
  if (!resource || resource.resource_type !== "mount") return [];
  return resource.special_features ?? [];
}

export function resourceVehicle(resource: Resource | undefined): VehicleConfig | null {
  if (!resource || resource.resource_type !== "mount") return null;
  return resource.vehicle ?? null;
}
