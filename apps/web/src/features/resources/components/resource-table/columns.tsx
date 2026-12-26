import { AlertTriangle } from "lucide-react";
import type { ReactNode } from "react";
import { ResourceTypeBadge } from "@/features/resources/components/badges/ResourceTypeBadge";
import { ResourceStatusBadge } from "@/features/resources/components/badges/ResourceStatusBadge";
import { ResourceTagBadge } from "@/features/resources/components/badges/ResourceTagBadge";
import { PatchJobStatusBadge } from "@/features/resources/components/badges/PatchJobStatusBadge";
import { SortHeader } from "@/features/resources/components/SortHeader";
import { formatDateTime } from "@/shared/format";
import { resourceTier } from "@/shared/resourceTypes";
import { ResourceNameCell } from "./ResourceNameCell";
import { MissingRequiredBadge } from "./MissingRequiredBadge";
import { SpecialFeatureBadges } from "./SpecialFeatureBadges";
import { ItemCell } from "../ItemCell";
import { DropSourceLink } from "../DropSourceLink";
import { formatDrop } from "../../lib/dropFormat";
import type { SortKey, SortOrder } from "../../lib/resourceList";
import type { ResourceColumnKey } from "../../lib/tableColumns";
import type { PatchJob, Resource } from "@/shared/types";

export interface ColumnDef {
  key: ResourceColumnKey;
  /** 该列只在对应页签开关开启时存在 */
  requires?: "item" | "features" | "patch_status";
  header: ReactNode;
  cell: (resource: Resource) => ReactNode;
  cellClassName?: string;
}

interface BuildColumnDefsParams {
  sortKey: SortKey;
  sortOrder: SortOrder;
  setSort: (key: SortKey) => void;
  patchJobs?: Map<number, PatchJob>;
  expandedId: number | null;
  setExpandedId: (id: number | null) => void;
}

export function buildColumnDefs({
  sortKey,
  sortOrder,
  setSort,
  patchJobs,
  expandedId,
  setExpandedId,
}: BuildColumnDefsParams): ColumnDef[] {
  const sortHeader = (label: string, key: SortKey) => (
    <SortHeader
      label={label}
      active={sortKey === key}
      order={sortOrder}
      onClick={() => setSort(key)}
    />
  );

  return [
    {
      key: "resource",
      header: sortHeader("资源", "resource"),
      cell: (resource) => <ResourceNameCell resource={resource} />,
    },
    {
      key: "id",
      header: sortHeader("ID", "id"),
      cell: (resource) => String(resource.id).padStart(4, "0"),
    },
    {
      key: "type",
      header: sortHeader("类型", "resource_type"),
      cell: (resource) => <ResourceTypeBadge resource={resource} />,
    },
    {
      key: "tier",
      header: sortHeader("星级/稀有度", "tier"),
      cell: (resource) => resourceTier(resource) || "—",
    },
    {
      key: "drop",
      header: sortHeader("掉落来源", "drop"),
      cell: (resource) => {
        const text = formatDrop(resource.drop);
        return (
          <span className="block max-w-[150px] truncate" title={text}>
            <DropSourceLink
              source={resource.drop.source}
              entry={resource.drop.entry}
              label={text}
              className="text-accent hover:text-accent-hover hover:underline"
            />
          </span>
        );
      },
    },
    {
      key: "item",
      requires: "item",
      header: <th>物品</th>,
      cell: (resource) => <ItemCell resource={resource} />,
      cellClassName: "max-w-[170px]",
    },
    {
      key: "status",
      header: <th>状态</th>,
      cell: (resource) => (
        <>
          <ResourceStatusBadge resource={resource} />
          <MissingRequiredBadge resource={resource} />
        </>
      ),
    },
    {
      key: "patch_status",
      requires: "patch_status",
      header: <th>补丁任务</th>,
      cell: (resource) => <PatchJobStatusBadge job={patchJobs?.get(resource.id)} />,
    },
    {
      key: "tags",
      header: <th>标签</th>,
      cell: (resource) => <ResourceTagBadge resource={resource} />,
    },
    {
      key: "features",
      requires: "features",
      header: <th>功能</th>,
      cell: (resource) => <SpecialFeatureBadges resource={resource} />,
    },
    {
      key: "conflicts",
      header: <th>冲突</th>,
      cell: (resource) =>
        resource.duplicate_issues && resource.duplicate_issues.length > 0 ? (
          <button
            type="button"
            onClick={() => setExpandedId(expandedId === resource.id ? null : resource.id)}
            className="inline-flex items-center gap-1 rounded bg-danger/10 px-2 py-0.5 text-xs font-medium text-danger hover:bg-danger/20"
            title="点击查看重复 ID 冲突详情"
          >
            <AlertTriangle className="h-3.5 w-3.5" />
            {resource.duplicate_issues.length}
          </button>
        ) : (
          <span className="text-text-secondary">—</span>
        ),
    },
    {
      key: "created_at",
      header: sortHeader("添加时间", "created_at"),
      cell: (resource) => formatDateTime(resource.created_at),
      cellClassName: "whitespace-nowrap text-[11px] text-text-secondary",
    },
    {
      key: "updated_at",
      header: sortHeader("修改时间", "updated_at"),
      cell: (resource) => formatDateTime(resource.updated_at),
      cellClassName: "whitespace-nowrap text-[11px] text-text-secondary",
    },
  ];
}
