import { Fragment, useState } from "react";
import { Search } from "lucide-react";
import { buildColumnDefs, type ColumnDef } from "./resource-table/columns";
import { ConflictDetailRow } from "./resource-table/ConflictDetailRow";
import { ResourceRowActions } from "./resource-table/ResourceRowActions";
import type { SortKey, SortOrder } from "../lib/resourceList";
import type { ResourceColumnKey } from "../lib/tableColumns";
import type { PatchJob, Resource } from "@/shared/types";

interface ResourceTableProps {
  currentItems: Resource[];
  sortKey: SortKey;
  sortOrder: SortOrder;
  setSort: (key: SortKey) => void;
  isLoading: boolean;
  error: Error | null;
  showFeatures?: boolean;
  /** 物品列（坐骑 .additem 速览）；坐骑页签开启 */
  showItemColumn?: boolean;
  /** 补丁任务索引（资源 ID → 任务），用于显示流水线位置 */
  patchJobs?: Map<number, PatchJob>;
  showPatchStatus?: boolean;
  /** 列显隐：由 ResourceListPage 注入（localStorage 持久化） */
  isVisible: (key: ResourceColumnKey) => boolean;
}

export function ResourceTable({
  currentItems,
  sortKey,
  sortOrder,
  setSort,
  isLoading,
  error,
  showFeatures = false,
  showItemColumn = false,
  patchJobs,
  showPatchStatus = false,
  isVisible,
}: ResourceTableProps) {
  const [expandedId, setExpandedId] = useState<number | null>(null);

  const defs = buildColumnDefs({
    sortKey,
    sortOrder,
    setSort,
    patchJobs,
    expandedId,
    setExpandedId,
  });

  const requiresMet = (def: ColumnDef) =>
    !def.requires ||
    (def.requires === "item" && showItemColumn) ||
    (def.requires === "features" && showFeatures) ||
    (def.requires === "patch_status" && showPatchStatus);

  const visibleDefs = defs.filter((d) => isVisible(d.key) && requiresMet(d));

  if (isLoading) {
    return <p className="px-5 py-8 text-center text-text-secondary">加载中...</p>;
  }

  if (error) {
    return (
      <p className="px-5 py-8 text-center text-danger">
        加载失败：{error instanceof Error ? error.message : String(error)}
      </p>
    );
  }

  // 空态与冲突展开行的合并单元格列数：可见数据列 + 操作列
  const colSpan = visibleDefs.length + 1;

  return (
    <div className="table-scroll">
      <table className="data-table w-full">
        <thead>
          <tr>
            {visibleDefs.map((def) => (
              <Fragment key={def.key}>{def.header}</Fragment>
            ))}
            <th style={{ textAlign: "right" }}>操作</th>
          </tr>
        </thead>
        <tbody>
          {currentItems.map((resource) => (
            <Fragment key={`${resource.resource_type}-${resource.id}`}>
              <tr>
                {visibleDefs.map((def) => (
                  <td key={def.key} className={def.cellClassName}>
                    {def.cell(resource)}
                  </td>
                ))}
                <ResourceRowActions resource={resource} />
              </tr>
              {expandedId === resource.id &&
                resource.duplicate_issues &&
                resource.duplicate_issues.length > 0 && (
                  <ConflictDetailRow
                    resource={resource}
                    colSpan={colSpan}
                    onClose={() => setExpandedId(null)}
                  />
                )}
            </Fragment>
          ))}
          {currentItems.length === 0 && (
            <tr>
              <td colSpan={colSpan} className="whitespace-normal">
                <div className="empty-state">
                  <Search className="mb-3 h-12 w-12 text-text-tertiary" />
                  <h3>暂无资源</h3>
                  <p>当前筛选条件下没有找到资源，请尝试调整搜索或筛选条件。</p>
                </div>
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
