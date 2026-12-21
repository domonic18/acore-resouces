import type { LucideIcon } from "lucide-react";
import {
  LayoutDashboard,
  Boxes,
  Shirt,
  FolderTree,
  Database,
  Package,
  Settings,
  Users,
  HardDriveDownload,
} from "lucide-react";

export interface NavItem {
  label: string;
  path: string;
  icon: LucideIcon;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

const RESOURCE_TYPE_LABEL: Record<string, string> = {
  mount: "坐骑",
  pet: "宠物",
  npc: "NPC",
  costume: "变装",
};

/** viewer 角色的导航分组：按实际权限（perms）生成可访问的入口。 */
export function buildViewerNavGroups(
  hasPerm: (code: string) => boolean,
  perms: string[],
): NavGroup[] {
  const groups: NavGroup[] = [];
  if (perms.length > 0) {
    groups.push({
      label: "资源浏览",
      items: [
        {
          label:
            perms.length === 1 ? `${RESOURCE_TYPE_LABEL[perms[0] ?? ""] ?? ""}资源` : "全部资源",
          path: "/resources",
          icon: Boxes,
        },
      ],
    });
  }
  if (hasPerm("dist")) {
    groups.push({
      label: "补丁下载",
      items: [{ label: "补丁下载", path: "/dist", icon: HardDriveDownload }],
    });
  }
  return groups;
}

/** admin 角色的导航分组（全部入口）。 */
export const adminNavGroups: NavGroup[] = [
  {
    label: "概览",
    items: [{ label: "仪表盘", path: "/", icon: LayoutDashboard }],
  },
  {
    label: "资源制作",
    items: [
      { label: "资源管理", path: "/resources", icon: Boxes },
      { label: "变装", path: "/resources?type=costume", icon: Shirt },
      { label: "资源目录", path: "/resources/folders", icon: FolderTree },
      { label: "DBC 数据", path: "/dbc", icon: Database },
    ],
  },
  {
    label: "补丁工坊",
    items: [{ label: "MPQ 查看", path: "/mpq", icon: Package }],
  },
  {
    label: "发布分发",
    items: [{ label: "补丁下载", path: "/dist", icon: HardDriveDownload }],
  },
  {
    label: "系统",
    items: [
      { label: "设置", path: "/settings", icon: Settings },
      { label: "账号权限", path: "/accounts", icon: Users },
    ],
  },
];

/** 判断导航项是否处于激活态（/resources 排除资源目录子路由与「变装」快捷入口）。 */
export function isActive(path: string, pathname: string, search = ""): boolean {
  const queryIndex = path.indexOf("?");
  if (queryIndex !== -1) {
    const base = path.slice(0, queryIndex);
    if (pathname !== base) return false;
    const current = new URLSearchParams(search);
    return [...new URLSearchParams(path.slice(queryIndex + 1)).entries()].every(
      ([key, value]) => current.get(key) === value,
    );
  }
  if (path === "/") return pathname === "/";
  if (pathname === path) {
    if (path === "/resources") {
      return new URLSearchParams(search).get("type") !== "costume";
    }
    return true;
  }
  if (path === "/resources") {
    return pathname.startsWith("/resources/") && !pathname.startsWith("/resources/folders");
  }
  return pathname.startsWith(`${path}/`);
}
