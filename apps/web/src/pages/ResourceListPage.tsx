import { useSearchParams, useLocation, Navigate } from "react-router-dom";
import { Search, X } from "lucide-react";
import { cn } from "@/shared/utils";
import { useEffect, useMemo, useState } from "react";
import {
  ALL_RESOURCE_TYPES,
  RESOURCE_TYPE_REGISTRY,
  getResourceTypeMeta,
  parseResourceType,
} from "@/shared/resource-types";
import type { ResourceType } from "@/shared/types";
import { useResourceListData } from "@/features/resources/hooks/useResourceListData";
import { useResourceListFilters } from "@/features/resources/hooks/useResourceListFilters";
import { ResourceFilters } from "@/features/resources/components/ResourceFilters";
import { ResourceColumnConfig } from "@/features/resources/components/ResourceColumnConfig";
import { ResourceTable } from "@/features/resources/components/ResourceTable";
import { useResourceColumnVisibility } from "@/features/resources/lib/tableColumns";
import type { ResourceColumnKey } from "@/features/resources/lib/tableColumns";
import { ResourcePagination } from "@/features/resources/components/ResourcePagination";
import { BulkPatchExportButton } from "@/features/resources/components/BulkPatchExportButton";
import {
  toJobMap,
  useMountPatchJobs,
} from "@/features/resources/hooks/useMountPatchJobs";
import { useAuth, resourcePermsOf } from "@/features/auth/useAuth";

const PAGE_SIZE = 20;

export function ResourceListPage() {
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const { isAdmin } = useAuth();
  const perms = resourcePermsOf(useAuth().user);
  // 页签只有具体类型；viewer 仅显示已授权类型
  const visibleTypes = ALL_RESOURCE_TYPES.filter(
    (key) => isAdmin || perms.includes(key),
  );
  const allowedKeys: readonly ResourceType[] = isAdmin
    ? ALL_RESOURCE_TYPES
    : ALL_RESOURCE_TYPES.filter((k) => perms.includes(k));
  const typeParam = parseResourceType(searchParams.get("type"));

  useEffect(() => {
    if (location.state?.restoreScroll) {
      const scrollY = sessionStorage.getItem("resourceListScrollY");
      if (scrollY) {
        window.scrollTo(0, parseInt(scrollY, 10));
        sessionStorage.removeItem("resourceListScrollY");
      }
    }
  }, [location.state]);

  const { allItems, isLoading, error, countMap } = useResourceListData(
    typeParam,
    allowedKeys,
  );

  const {
    searchInput,
    setSearchInput,
    applySearch,
    clearSearch,
    sortKey,
    sortOrder,
    setSort,
    currentItems,
    sorted,
    totalPages,
    page,
    updateParam,
    toggleParamValue,
    categoryOptions,
    tierOptions,
    tagOptions,
  } = useResourceListFilters(allItems);

  const [selectedIds, setSelectedIds] = useState<number[]>([]);

  // 列显隐：按类型持久化在 localStorage（resource-cols:{type}:v1）
  const columnVisibility = useResourceColumnVisibility(typeParam);

  // 当前页签可配置的列：条件列随页签/权限开关
  const availableColumnKeys = useMemo(() => {
    const keys: ResourceColumnKey[] = [
      "id",
      "type",
      "tier",
      "drop",
      "status",
      "tags",
      "conflicts",
      "created_at",
      "updated_at",
    ];
    const meta = getResourceTypeMeta(typeParam);
    if (meta?.hasItem) keys.push("item");
    if (meta?.hasFeatures) keys.push("features");
    if (meta?.hasPatchJobs && isAdmin) keys.push("patch_status");
    return keys;
  }, [typeParam, isAdmin]);

  // 补丁任务状态：让列表页直接显示每只坐骑在补丁流水线上的位置
  const patchJobsQuery = useMountPatchJobs(isAdmin);
  const patchJobMap = useMemo(
    () => toJobMap(patchJobsQuery.data ?? []),
    [patchJobsQuery.data],
  );

  const handleSelect = (id: number, selected: boolean) => {
    setSelectedIds((prev) =>
      selected ? [...prev, id] : prev.filter((itemId) => itemId !== id),
    );
  };

  const handleSelectAll = (selected: boolean) => {
    const pageIds = currentItems.map((r) => r.id);
    setSelectedIds((prev) => {
      const withoutPage = prev.filter((id) => !pageIds.includes(id));
      return selected ? [...withoutPage, ...pageIds] : withoutPage;
    });
  };

  const canBulkExport =
    getResourceTypeMeta(typeParam)?.supportsPatchExport ?? false;

  // 选中的坐骑对象（对话框里要显示名称与预检结果）
  const selectedResources = useMemo(
    () => (allItems ?? []).filter((item) => selectedIds.includes(item.id)),
    [allItems, selectedIds],
  );

  // 无 ?type（parse 回退 "all"）或越权类型 → 落到首个允许类型（admin 即坐骑）
  if (typeParam === "all" || !allowedKeys.includes(typeParam)) {
    return <Navigate to={`/resources?type=${allowedKeys[0]}`} replace />;
  }

  const meta = RESOURCE_TYPE_REGISTRY[typeParam];

  return (
    <div className="content">
      <header className="topbar">
        <h1 className="page-title">资源管理</h1>
        <div className="topbar-actions">
          <div className={cn("search-box", searchInput && "has-clear")}>
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && applySearch()}
              placeholder="搜索名称、ID、模型/M2 文件..."
            />
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-text-tertiary" />
            {searchInput && (
              <button
                type="button"
                className="search-clear"
                onClick={clearSearch}
                title="清空搜索"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
      </header>

      <div className="card">
        <div className="tabs">
          {visibleTypes.map((key) => (
            <button
              key={key}
              className={cn("tab", typeParam === key && "active")}
              onClick={() => updateParam("type", key)}
            >
              {RESOURCE_TYPE_REGISTRY[key].label} ({countMap[key] ?? "-"})
            </button>
          ))}
        </div>

        <ResourceFilters
          typeParam={typeParam}
          searchParams={searchParams}
          categoryOptions={categoryOptions}
          tierOptions={tierOptions}
          tagOptions={tagOptions}
          updateParam={updateParam}
          toggleParamValue={toggleParamValue}
          toolbarActions={
            <ResourceColumnConfig
              availableKeys={availableColumnKeys}
              hidden={columnVisibility.hidden}
              onToggle={columnVisibility.toggle}
              onReset={columnVisibility.reset}
            />
          }
        />

        {/* 批量勾选与补丁导出是编辑者（管理员）的工作流，查看者不展示 */}
        {isAdmin && (
          <div className="flex items-center justify-between gap-4 border-b border-border bg-bg-surface px-5 py-3">
            <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-xs text-text-secondary">
              {selectedResources.length > 0 ? (
                <>
                  <span className="shrink-0">已选</span>
                  <span className="font-semibold tabular-nums text-text-primary">
                    {selectedResources.length}
                  </span>
                  <span className="shrink-0">项：</span>
                  {selectedResources.slice(0, 4).map((item) => (
                    <span
                      key={item.id}
                      className="badge badge-gray max-w-[12rem] truncate"
                      title={item.name || item.model_folder}
                    >
                      {item.name || item.model_folder}
                    </span>
                  ))}
                  {selectedResources.length > 4 && (
                    <span className="shrink-0 text-text-tertiary">
                      等 {selectedResources.length} 项
                    </span>
                  )}
                </>
              ) : (
                <span className="text-text-tertiary">
                  勾选资源后可批量进入补丁向导
                </span>
              )}
            </div>
            <div className="shrink-0">
              <BulkPatchExportButton
                resources={selectedResources}
                disabled={!canBulkExport}
              />
            </div>
          </div>
        )}

        <ResourceTable
          currentItems={currentItems}
          sortKey={sortKey}
          sortOrder={sortOrder}
          setSort={setSort}
          isLoading={isLoading}
          error={error}
          selectedIds={isAdmin ? selectedIds : undefined}
          onSelect={isAdmin ? handleSelect : undefined}
          onSelectAll={isAdmin ? handleSelectAll : undefined}
          showFeatures={meta.hasFeatures}
          showItemColumn={meta.hasItem}
          showPatchStatus={meta.hasPatchJobs && isAdmin}
          patchJobs={patchJobMap}
          isVisible={columnVisibility.isVisible}
        />

        {!isLoading && !error && (
          <ResourcePagination
            total={sorted.length}
            page={page}
            pageSize={PAGE_SIZE}
            totalPages={totalPages}
            updateParam={updateParam}
          />
        )}
      </div>
    </div>
  );
}
