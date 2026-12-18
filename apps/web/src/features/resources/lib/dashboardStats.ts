import type { Resource } from "@/shared/types";
import { resourceCategory, resourceTier, TIER_ORDER } from "@/shared/resourceTypes";
import { hasMissingRequired, hasOfficialItemData } from "@/features/resources/lib/resourceList";

export interface StatRow {
  label: string;
  value: number;
  to: string;
  colorClass: string;
}

const STAR_ORDER: readonly string[] = [...TIER_ORDER].reverse();

const BAR_COLORS = [
  "bg-blue-500",
  "bg-purple-500",
  "bg-green-500",
  "bg-orange-500",
  "bg-pink-500",
  "bg-cyan-500",
];

function barColor(index: number): string {
  return BAR_COLORS[index % BAR_COLORS.length] ?? "bg-border";
}

function mountFilterUrl(params: Record<string, string>): string {
  const query = new URLSearchParams({ type: "mount", ...params });
  return `/resources?${query.toString()}`;
}

function groupByField(
  mounts: Resource[],
  getField: (r: Resource) => string | null | undefined,
  urlParam: string,
): StatRow[] {
  const counts = new Map<string, number>();
  let unlabeled = 0;
  for (const r of mounts) {
    const field = getField(r);
    if (!field) {
      unlabeled += 1;
      continue;
    }
    counts.set(field, (counts.get(field) ?? 0) + 1);
  }
  const rows = [...counts.entries()]
    .sort((a, b) => b[1] - a[1])
    .map(([label, value], i) => ({
      label,
      value,
      to: mountFilterUrl({ [urlParam]: label }),
      colorClass: barColor(i),
    }));
  if (unlabeled > 0) {
    rows.push({
      label: "未标注",
      value: unlabeled,
      to: "",
      colorClass: "bg-border",
    });
  }
  return rows;
}

function groupStarRating(mounts: Resource[]): StatRow[] {
  const counts = new Map<string, number>();
  let unlabeled = 0;
  for (const r of mounts) {
    const tier = resourceTier(r);
    if (!tier) {
      unlabeled += 1;
      continue;
    }
    counts.set(tier, (counts.get(tier) ?? 0) + 1);
  }
  const rows = [...counts.entries()]
    .sort(
      (a, b) =>
        (STAR_ORDER.indexOf(a[0]) + 1 || STAR_ORDER.length + 1) -
        (STAR_ORDER.indexOf(b[0]) + 1 || STAR_ORDER.length + 1),
    )
    .map(([label, value], i) => ({
      label,
      value,
      to: mountFilterUrl({ tier: label }),
      colorClass: barColor(i),
    }));
  if (unlabeled > 0) {
    rows.push({
      label: "未标注",
      value: unlabeled,
      to: "",
      colorClass: "bg-border",
    });
  }
  return rows;
}

export function computeMountStats(mounts: Resource[]): {
  byOrigin: StatRow[];
  byMountType: StatRow[];
  byStarRating: StatRow[];
  byAdded: StatRow[];
  byDebug: StatRow[];
  health: StatRow[];
} {
  const officialCount = mounts.filter(hasOfficialItemData).length;

  return {
    byOrigin: [
      {
        label: "官方数据",
        value: officialCount,
        to: mountFilterUrl({ origin: "official" }),
        colorClass: "bg-blue-500",
      },
      {
        label: "自定义数据",
        value: mounts.length - officialCount,
        to: mountFilterUrl({ origin: "custom" }),
        colorClass: "bg-purple-500",
      },
    ],
    byMountType: groupByField(mounts, resourceCategory, "category"),
    byStarRating: groupStarRating(mounts),
    byAdded: [
      {
        label: "正式添加",
        value: mounts.filter((r) => r.added_status === "official").length,
        to: mountFilterUrl({ status: "official" }),
        colorClass: "bg-green-500",
      },
      {
        label: "测试添加",
        value: mounts.filter((r) => r.added_status === "testing").length,
        to: mountFilterUrl({ status: "testing" }),
        colorClass: "bg-blue-500",
      },
      {
        label: "未添加",
        value: mounts.filter((r) => r.added_status === "not_added").length,
        to: mountFilterUrl({ status: "not_added" }),
        colorClass: "bg-cyan-500",
      },
    ],
    byDebug: [
      {
        label: "调试通过",
        value: mounts.filter((r) => r.debug_status === "passed").length,
        to: mountFilterUrl({ status: "passed" }),
        colorClass: "bg-green-500",
      },
      {
        label: "待调试",
        value: mounts.filter((r) => r.debug_status === "pending").length,
        to: mountFilterUrl({ status: "pending" }),
        colorClass: "bg-orange-500",
      },
      {
        label: "调试不通过",
        value: mounts.filter((r) => r.debug_status === "failed").length,
        to: mountFilterUrl({ status: "failed" }),
        colorClass: "bg-red-500",
      },
    ],
    health: [
      {
        label: "必填缺失",
        value: mounts.filter(hasMissingRequired).length,
        to: mountFilterUrl({ required: "missing" }),
        colorClass: "bg-red-500",
      },
      {
        label: "数据冲突",
        value: mounts.filter((r) => (r.duplicate_issues?.length ?? 0) > 0).length,
        to: mountFilterUrl({ status: "conflict" }),
        colorClass: "bg-amber-500",
      },
    ],
  };
}
