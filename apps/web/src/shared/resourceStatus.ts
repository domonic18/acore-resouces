import type { AddedStatus, DebugStatus, ResourceStage } from "@/shared/types";

/** 客户端实测状态选项（前端唯一真相源） */
export const DEBUG_STATUS_OPTIONS: { value: DebugStatus; label: string }[] = [
  { value: "pending", label: "待调试" },
  { value: "passed", label: "调试通过" },
  { value: "failed", label: "调试不通过" },
];

/** 补丁添加状态选项（前端唯一真相源） */
export const ADDED_STATUS_OPTIONS: { value: AddedStatus; label: string }[] = [
  { value: "not_added", label: "未添加" },
  { value: "testing", label: "测试添加" },
  { value: "official", label: "正式添加" },
];

/** 资源阶段标签（后端 STAGE_LABELS 的镜像；阶段只做展示，发布资格看 in_lineup） */
export const STAGE_LABELS: Record<ResourceStage, string> = {
  candidate: "候选",
  testing: "测试中",
  shipped: "已上线",
  retired: "已下架",
  eliminated: "已淘汰",
};

/** 阶段徽标配色 */
export const STAGE_BADGE_CLASS: Record<ResourceStage, string> = {
  candidate: "badge-gray",
  testing: "badge-blue",
  shipped: "badge-success",
  retired: "badge-orange",
  eliminated: "badge-danger",
};

export function debugStatusLabel(status: DebugStatus): string {
  return DEBUG_STATUS_OPTIONS.find((o) => o.value === status)?.label ?? status;
}

export function addedStatusLabel(status: AddedStatus): string {
  return ADDED_STATUS_OPTIONS.find((o) => o.value === status)?.label ?? status;
}

export function stageLabel(stage: ResourceStage): string {
  return STAGE_LABELS[stage] ?? stage;
}
