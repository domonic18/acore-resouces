import { Link, useLocation } from "react-router-dom";
import { Fragment, useState } from "react";
import {
  Check,
  Copy,
  Pencil,
  Eye,
  Search,
  Sparkles,
  Package,
  AlertTriangle,
  X,
} from "lucide-react";
import { useCanWrite } from "@/features/auth/useAuth";
import { ResourceThumb } from "@/components/ResourceThumb";
import { ResourceTypeBadge } from "@/components/badges/ResourceTypeBadge";
import { ResourceStatusBadge } from "@/components/badges/ResourceStatusBadge";
import { ResourceTagBadge } from "@/components/badges/ResourceTagBadge";
import { SpecialFeatureBadge } from "@/components/badges/SpecialFeatureBadge";
import { PatchJobStatusBadge } from "@/components/badges/PatchJobStatusBadge";
import { SortHeader } from "@/components/table/SortHeader";
import { formatDateTime } from "@/shared/format";
import { ItemCell } from "./ItemCell";
import { formatDrop } from "../lib/resource-list";
import { resourceFeatures, resourceTier } from "@/shared/resource-types";
import { getMissingRequiredFields } from "../requiredFields";
import type { ResourceColumnKey } from "../lib/tableColumns";
import type { PatchJob, Resource } from "@/shared/types";
import type { SortKey, SortOrder } from "../lib/resource-list";

function CopyResourceButton({ resource }: { resource: Resource }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async (event: React.MouseEvent<HTMLButtonElement>) => {
    event.preventDefault();
    event.stopPropagation();
    const text = `${String(resource.id).padStart(4, "0")} ${resource.name || resource.model_folder} (${resource.model_folder})`;
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      className="btn btn-icon btn-sm btn-ghost shrink-0 text-text-tertiary hover:text-text-primary"
      title="复制资源信息"
      aria-label="复制资源信息"
    >
      {copied ? (
        <Check className="h-3.5 w-3.5 text-success" />
      ) : (
        <Copy className="h-3.5 w-3.5" />
      )}
    </button>
  );
}

function MissingRequiredBadge({ resource }: { resource: Resource }) {
  const labels = getMissingRequiredFields(resource);
  if (labels.length === 0) return null;
  return (
    <span
      className="ml-1 inline-flex items-center rounded bg-danger/10 px-1.5 py-0.5 text-xs font-medium text-danger"
      title={`缺失：${labels.join("、")}`}
    >
      必填缺失 {labels.length}
    </span>
  );
}

interface ResourceTableProps {
  currentItems: Resource[];
  sortKey: SortKey;
  sortOrder: SortOrder;
  setSort: (key: SortKey) => void;
  isLoading: boolean;
  error: Error | null;
  /** 勾选列（批量补丁导出）仅供编辑者；不传即整体隐藏，查看者无此交互 */
  selectedIds?: number[];
  onSelect?: (id: number, selected: boolean) => void;
  onSelectAll?: (selected: boolean) => void;
  showFeatures?: boolean;
  /** 物品列（坐骑 .additem 速览）；坐骑页签开启 */
  showItemColumn?: boolean;
  /** 补丁任务索引（资源 ID → 任务），用于显示流水线位置 */
  patchJobs?: Map<number, PatchJob>;
  showPatchStatus?: boolean;
  /** 列显隐：由 ResourceListPage 注入（localStorage 持久化） */
  isVisible: (key: ResourceColumnKey) => boolean;
}

function SpecialFeatureBadges({ resource }: { resource: Resource }) {
  const features = resourceFeatures(resource);
  if (features.length === 0) return <span className="text-text-secondary">—</span>;
  const visible = features.slice(0, 2);
  const rest = features.length - visible.length;
  return (
    <div className="flex flex-wrap items-center gap-1">
      {visible.map((f) => (
        <SpecialFeatureBadge key={f} feature={f} />
      ))}
      {rest > 0 && (
        <span
          className="badge badge-gray"
          title={features.slice(2).join("、")}
        >
          +{rest}
        </span>
      )}
    </div>
  );
}

interface ColumnDef {
  key: ResourceColumnKey;
  /** 该列只在对应页签开关开启时存在 */
  requires?: "item" | "features" | "patch_status";
  header: React.ReactNode;
  cell: (resource: Resource) => React.ReactNode;
  cellClassName?: string;
}

export function ResourceTable({
  currentItems,
  sortKey,
  sortOrder,
  setSort,
  isLoading,
  error,
  selectedIds = [],
  onSelect,
  onSelectAll,
  showFeatures = false,
  showItemColumn = false,
  patchJobs,
  showPatchStatus = false,
  isVisible,
}: ResourceTableProps) {
  const location = useLocation();
  const canWrite = useCanWrite();
  const [expandedId, setExpandedId] = useState<number | null>(null);

  const selectable = Boolean(onSelect && onSelectAll);

  const saveScrollAndNavigate = () => {
    sessionStorage.setItem("resourceListScrollY", String(window.scrollY));
  };

  const listState = { from: location };

  const sortHeader = (label: string, key: SortKey) => (
    <SortHeader
      label={label}
      active={sortKey === key}
      order={sortOrder}
      onClick={() => setSort(key)}
    />
  );

  const defs: ColumnDef[] = [
    {
      key: "resource",
      header: sortHeader("资源", "resource"),
      cell: (resource) => (
        <div className="flex items-center gap-2">
          <Link
            to={`/resources/${resource.resource_type}/${resource.id}`}
            state={listState}
            onClick={saveScrollAndNavigate}
            className="name-cell min-w-0 flex-1"
            title={resource.name || resource.model_folder}
          >
            <ResourceThumb resource={resource} />
            <div className="min-w-0">
              <div className="resource-name truncate">
                {resource.name || resource.model_folder}
              </div>
              <div className="resource-meta truncate">
                id: {String(resource.id).padStart(4, "0")} ·{" "}
                {resource.model_folder}
              </div>
            </div>
          </Link>
          <CopyResourceButton resource={resource} />
        </div>
      ),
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
            {text}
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
      cell: (resource) => (
        <PatchJobStatusBadge job={patchJobs?.get(resource.id)} />
      ),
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
            onClick={() =>
              setExpandedId(expandedId === resource.id ? null : resource.id)
            }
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

  const requiresMet = (def: ColumnDef) =>
    !def.requires ||
    (def.requires === "item" && showItemColumn) ||
    (def.requires === "features" && showFeatures) ||
    (def.requires === "patch_status" && showPatchStatus);

  const visibleDefs = defs.filter((d) => isVisible(d.key) && requiresMet(d));

  if (isLoading) {
    return (
      <p className="px-5 py-8 text-center text-text-secondary">加载中...</p>
    );
  }

  if (error) {
    return (
      <p className="px-5 py-8 text-center text-danger">
        加载失败：{error instanceof Error ? error.message : String(error)}
      </p>
    );
  }

  const allSelected =
    currentItems.length > 0 &&
    currentItems.every((r) => selectedIds.includes(r.id));
  const someSelected =
    currentItems.some((r) => selectedIds.includes(r.id)) && !allSelected;

  const handleSelectAll = () => {
    onSelectAll?.(!allSelected);
  };

  // 空态与冲突展开行的合并单元格列数：可见数据列 + 勾选列 + 操作列
  const colSpan = visibleDefs.length + (selectable ? 1 : 0) + 1;

  return (
    <div className="overflow-x-auto">
      <table className="data-table w-full">
        <thead>
          <tr>
            {selectable && (
              <th style={{ width: 40 }}>
                <input
                  type="checkbox"
                  checked={allSelected}
                  ref={(el) => {
                    if (el) el.indeterminate = someSelected;
                  }}
                  onChange={handleSelectAll}
                />
              </th>
            )}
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
                {selectable && (
                  <td>
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(resource.id)}
                      onChange={(e) => onSelect?.(resource.id, e.target.checked)}
                    />
                  </td>
                )}
                {visibleDefs.map((def) => (
                  <td key={def.key} className={def.cellClassName}>
                    {def.cell(resource)}
                  </td>
                ))}
                <td className="whitespace-nowrap text-right">
                  <div className="inline-flex items-center justify-end gap-1.5">
                    <Link
                      to={`/resources/${resource.resource_type}/${resource.id}`}
                      state={listState}
                      onClick={saveScrollAndNavigate}
                      className="btn btn-icon btn-sm"
                      title={canWrite ? "编辑资源" : "查看详情"}
                      aria-label={canWrite ? "编辑资源" : "查看详情"}
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </Link>
                    {canWrite && (
                      <Link
                        to={`/preview/${resource.resource_type}/${resource.id}`}
                        state={listState}
                        onClick={saveScrollAndNavigate}
                        className="btn btn-icon btn-sm btn-primary"
                        title="预览模型"
                        aria-label="预览模型"
                      >
                        <Eye className="h-3.5 w-3.5" />
                      </Link>
                    )}
                    {resource.official_db.spell_wowhead_url && (
                      <a
                        href={resource.official_db.spell_wowhead_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="btn btn-icon btn-sm btn-ghost text-text-tertiary hover:text-accent"
                        title="查看 Wowhead 法术页"
                        aria-label="查看 Wowhead 法术页"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Sparkles className="h-3.5 w-3.5" />
                      </a>
                    )}
                    {resource.official_db.item_wowhead_url && (
                      <a
                        href={resource.official_db.item_wowhead_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="btn btn-icon btn-sm btn-ghost text-text-tertiary hover:text-accent"
                        title="查看 Wowhead 物品页"
                        aria-label="查看 Wowhead 物品页"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Package className="h-3.5 w-3.5" />
                      </a>
                    )}
                  </div>
                </td>
              </tr>
              {expandedId === resource.id &&
                resource.duplicate_issues &&
                resource.duplicate_issues.length > 0 && (
                  <tr
                    key={`${resource.resource_type}-${resource.id}-conflicts`}
                  >
                    <td colSpan={colSpan}>
                      <div className="bg-danger/5 px-4 py-3">
                        <div className="flex items-center justify-between">
                          <h4 className="text-sm font-semibold text-danger">
                            重复 ID 冲突详情
                          </h4>
                          <button
                            type="button"
                            onClick={() => setExpandedId(null)}
                            className="btn btn-icon btn-xs btn-ghost text-text-tertiary hover:text-text-primary"
                            title="收起"
                            aria-label="收起"
                          >
                            <X className="h-4 w-4" />
                          </button>
                        </div>
                        <ul className="mt-2 space-y-2">
                          {resource.duplicate_issues.map((issue, idx) => (
                            <li key={idx} className="text-sm">
                              <div className="font-medium text-text-primary">
                                {issue.field} = {issue.value}
                              </div>
                              <div className="text-text-secondary">
                                冲突资源：
                                {issue.resources.map((conflict, cidx) => (
                                  <span key={conflict.id}>
                                    {cidx > 0 && "、"}
                                    <Link
                                      to={`/resources/${conflict.resource_type}/${conflict.id}`}
                                      state={listState}
                                      onClick={saveScrollAndNavigate}
                                      className="text-accent hover:underline"
                                    >
                                      {String(conflict.id).padStart(4, "0")}-
                                      {conflict.name || conflict.model_folder}
                                    </Link>
                                  </span>
                                ))}
                              </div>
                            </li>
                          ))}
                        </ul>
                      </div>
                    </td>
                  </tr>
                )}
            </Fragment>
          ))}
          {currentItems.length === 0 && (
            <tr>
              <td colSpan={colSpan}>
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
