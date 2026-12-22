import { useContext } from "react";
import type { AuthUser } from "@/shared/auth";
import { AuthContext } from "@/features/auth/context";
import { MANAGED_RESOURCE_TYPES } from "@/shared/resourceTypes";

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth 必须在 AuthProvider 内使用");
  return ctx;
}

/** 是否可执行写操作：仅管理员。用于禁用各处写按钮。 */
export function useCanWrite(): boolean {
  return useAuth().isAdmin;
}

/** 拥有的资源管理查看权限码（admin 全量；用于资源页签过滤）。NPC 不在资源管理范围，不计入 */
export function resourcePermsOf(user: AuthUser | null): string[] {
  if (!user) return [];
  if (user.role === "admin") return [...MANAGED_RESOURCE_TYPES];
  return MANAGED_RESOURCE_TYPES.filter((code) => (user.permissions ?? []).includes(code));
}

/** viewer 的落脚页：按权限选首个可访问页面；无任何权限 → /no-access */
export function viewerHome(user: AuthUser | null): string {
  if (!user) return "/login";
  const perms = user.permissions ?? [];
  if (perms.includes("dist")) return "/dist";
  if (MANAGED_RESOURCE_TYPES.some((code) => perms.includes(code))) return "/resources";
  return "/no-access";
}
