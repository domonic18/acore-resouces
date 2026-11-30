import type { AddedStatus, DebugStatus } from "@/shared/types";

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

export function debugStatusLabel(status: DebugStatus): string {
  return (
    DEBUG_STATUS_OPTIONS.find((o) => o.value === status)?.label ?? status
  );
}

export function addedStatusLabel(status: AddedStatus): string {
  return ADDED_STATUS_OPTIONS.find((o) => o.value === status)?.label ?? status;
}
