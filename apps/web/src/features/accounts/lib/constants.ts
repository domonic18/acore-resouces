import type { BadgeTone } from "@/shared/components/ui/Badge";
import { PERMISSION_DEFS } from "@/shared/auth";

export const ROLE_BADGE: Record<string, BadgeTone> = {
  admin: "orange",
  viewer: "gray",
};

/** 权限码 → 可读标签（无权限时的兜底文案）。 */
export function permissionLabels(codes: string[]): string {
  if (codes.length === 0) return "无查看权限";
  return PERMISSION_DEFS.filter((def) => codes.includes(def.code))
    .map((def) => def.label)
    .join(" / ");
}
