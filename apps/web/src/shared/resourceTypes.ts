import { z } from "zod";
import type { Resource, ResourceType, VehicleConfig } from "@/shared/types";

export type ResourceTypeFilter = ManagedResourceType | "all";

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
  | "acquisition"
  | "contents"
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
  acquisition: "获取渠道",
  contents: "内容物",
  notes: "备注",
  relationships: "关联校验",
  rawdata: "明细数据",
};

export type ResourceCategoryField =
  "mount_type" | "pet_type" | "npc_type" | "costume_type" | "item_type";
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
  /** 特殊功能标签字段（仅坐骑） */
  featuresField?: "special_features";
  /** 多人骑乘载具配置字段（仅坐骑） */
  vehicleField?: "vehicle";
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
  /** 资源管理产品范围（页签 / 列表计数 / 仪表盘 / 详情路由） */
  managed: boolean;
  /** 补丁流水线支持（与后端 SUPPORTED_PATCH_RESOURCE_TYPES 对齐） */
  patch: boolean;
}

export const RESOURCE_TYPE_REGISTRY = {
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
    featuresField: "special_features",
    vehicleField: "vehicle",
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
    managed: true,
    patch: true,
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
    managed: true,
    patch: true,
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
    managed: false,
    patch: false,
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
    managed: true,
    patch: true,
  },
  item: {
    key: "item",
    label: "物品",
    unofficialLabel: "非官方物品",
    badgeClass: "badge-cyan",
    categoryField: "item_type",
    categoryLabel: "物品分类",
    categoryFilterLabel: "分类",
    detailSections: [
      "basic",
      "item",
      "acquisition",
      "contents",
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
    managed: true,
    patch: false,
  },
} as const satisfies Record<ResourceType, ResourceTypeMeta>;

/** 后端全部资源类型（含 NPC）；按注册表定义顺序，registry / 描述器按它齐全 */
export const RESOURCE_TYPES = Object.keys(RESOURCE_TYPE_REGISTRY) as ResourceType[];

function metaOf(type: ResourceType): ResourceTypeMeta {
  return RESOURCE_TYPE_REGISTRY[type];
}

type TypesWhere<K extends "managed" | "patch"> = {
  [T in ResourceType]: (typeof RESOURCE_TYPE_REGISTRY)[T][K] extends true ? T : never;
}[ResourceType];

/**
 * 资源管理的产品范围：页签、列表计数、仪表盘统计、详情路由只覆盖游戏内确定要管理的类型。
 * NPC 不在此列（预览走资源目录），但仍是后端资源类型。
 */
export type ManagedResourceType = TypesWhere<"managed">;
export const MANAGED_RESOURCE_TYPES: readonly ManagedResourceType[] = RESOURCE_TYPES.filter(
  (type): type is ManagedResourceType => RESOURCE_TYPE_REGISTRY[type].managed,
);

export function isManagedResourceType(value: string): value is ManagedResourceType {
  return (MANAGED_RESOURCE_TYPES as readonly string[]).includes(value);
}

/** 补丁流水线支持的资源类型（与后端 SUPPORTED_PATCH_RESOURCE_TYPES 对齐） */
export type PatchResourceType = TypesWhere<"patch">;
export const PATCH_RESOURCE_TYPES: readonly PatchResourceType[] = RESOURCE_TYPES.filter(
  (type): type is PatchResourceType => RESOURCE_TYPE_REGISTRY[type].patch,
);

export const resourceTypeFilterSchema = z.enum(["all", ...MANAGED_RESOURCE_TYPES] as const);

export function parseResourceType(value: string | null): ResourceTypeFilter {
  const result = resourceTypeFilterSchema.safeParse(value);
  return result.success ? result.data : "all";
}

export function getResourceTypeMeta(type: ResourceTypeFilter): ResourceTypeMeta | null {
  return type === "all" ? null : RESOURCE_TYPE_REGISTRY[type];
}

/** 接受 wire 类型（含 NPC）：registry 对全部后端类型齐全，非资源管理范围的行也能渲染标签 */
export function getUnofficialLabel(type: ResourceType | "all"): string {
  return type === "all" ? "非官方" : RESOURCE_TYPE_REGISTRY[type].unofficialLabel;
}

function readResourceField(resource: Resource, field: string): unknown {
  return (resource as unknown as Record<string, unknown>)[field];
}

export function resourceCategory(resource: Resource | undefined): string | null {
  if (!resource) return null;
  const { categoryField } = metaOf(resource.resource_type);
  const value = readResourceField(resource, categoryField);
  return typeof value === "string" ? value : null;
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
  const { tierField } = metaOf(resource.resource_type);
  if (!tierField) return null;
  const value = readResourceField(resource, tierField);
  return typeof value === "string" ? value : null;
}

export function resourceFeatures(resource: Resource | undefined): string[] {
  if (!resource) return [];
  const { featuresField } = metaOf(resource.resource_type);
  if (!featuresField) return [];
  const value = readResourceField(resource, featuresField);
  return Array.isArray(value) ? (value as string[]) : [];
}

export function resourceVehicle(resource: Resource | undefined): VehicleConfig | null {
  if (!resource) return null;
  const { vehicleField } = metaOf(resource.resource_type);
  if (!vehicleField) return null;
  const value = readResourceField(resource, vehicleField);
  return (value as VehicleConfig | undefined) ?? null;
}
