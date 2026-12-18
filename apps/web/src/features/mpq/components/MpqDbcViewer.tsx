import { useEffect, useState } from "react";
import { Search } from "lucide-react";
import { cn } from "@/shared/utils";
import { useMpqDbcRecords } from "@/features/mpq/hooks/useMpqViewer";
import { DbcColumnConfig } from "@/features/dbc/components/DbcColumnConfig";
import { MpqRecordDetailCard } from "@/features/mpq/components/MpqRecordDetailCard";
import { loadColumns, saveColumns } from "@/features/dbc/lib/columns";
import type { DbcRecordRow } from "@/shared/types";
import { PAGE_SIZE } from "@/shared/constants";

const OP_OPTIONS = [
  { value: "contains", label: "包含" },
  { value: "eq", label: "等于" },
  { value: "gt", label: "大于" },
  { value: "lt", label: "小于" },
];

interface FilterState {
  field: string;
  op: string;
  value: string;
}

interface MpqDbcViewerProps {
  archive: string;
  path: string;
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  return String(value);
}

/** MPQ 档案内 DBC 文件的记录查看：过滤 + 分页 + 列配置 + 内嵌全字段详情。 */
export function MpqDbcViewer({ archive, path }: MpqDbcViewerProps) {
  const storageKey = `mpq-dbc-cols:${archive}:${path}`;
  const [draft, setDraft] = useState<FilterState>({ field: "ID", op: "gt", value: "" });
  const [applied, setApplied] = useState<FilterState | null>(null);
  const [page, setPage] = useState(1);
  const [visibleColumns, setVisibleColumns] = useState<string[]>([]);
  const [recordId, setRecordId] = useState<number | null>(null);

  const { data, isLoading, isError, error } = useMpqDbcRecords(archive, path, {
    page,
    page_size: PAGE_SIZE,
    field: applied?.field,
    op: applied?.op,
    value: applied?.value,
  });

  useEffect(() => {
    setDraft({ field: "ID", op: "gt", value: "" });
    setApplied(null);
    setPage(1);
    setRecordId(null);
  }, [archive, path]);

  useEffect(() => {
    if (data?.fields?.length) {
      setVisibleColumns(loadColumns(path, data.fields, storageKey));
    }
  }, [path, data?.fields, storageKey]);

  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  const applyFilter = () => {
    if (!draft.value.trim()) {
      setApplied(null);
    } else {
      setApplied({ ...draft, value: draft.value.trim() });
    }
    setPage(1);
  };

  const toggleColumn = (column: string) => {
    setVisibleColumns((prev) => {
      const next = prev.includes(column) ? prev.filter((c) => c !== column) : [...prev, column];
      saveColumns(path, next, storageKey);
      return next;
    });
  };

  return (
    <div className="space-y-4">
      <div className="card">
        <div className="card-header">
          <div className="min-w-0">
            <div className="card-title flex flex-wrap items-center gap-2">
              <span className="font-mono">{path}</span>
              <span className="badge badge-blue">DBC 记录</span>
              {data && <span className="badge badge-gray">{data.total} 条记录</span>}
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {data?.fields?.length ? (
              <DbcColumnConfig
                fields={data.fields}
                visibleColumns={visibleColumns}
                onToggle={toggleColumn}
              />
            ) : null}
          </div>
        </div>

        <div className="card-body">
          <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
            <select
              className="form-select-compact max-w-48 font-mono text-xs"
              value={draft.field}
              onChange={(e) => setDraft({ ...draft, field: e.target.value })}
            >
              {(data?.fields ?? []).map((field) => (
                <option key={field.name} value={field.name}>
                  {field.name}
                </option>
              ))}
            </select>
            <select
              className="form-select-compact"
              value={draft.op}
              onChange={(e) => setDraft({ ...draft, op: e.target.value })}
            >
              {OP_OPTIONS.map((op) => (
                <option key={op.value} value={op.value}>
                  {op.label}
                </option>
              ))}
            </select>
            <input
              type="text"
              className="form-input-compact w-40"
              placeholder="过滤值（按字段类型）"
              value={draft.value}
              onChange={(e) => setDraft({ ...draft, value: e.target.value })}
              onKeyDown={(e) => e.key === "Enter" && applyFilter()}
            />
            <button type="button" className="btn btn-sm" onClick={applyFilter}>
              <Search className="h-3.5 w-3.5" /> 搜索
            </button>
          </div>

          {isError && (
            <div className="mb-3 rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
              查询失败：{error instanceof Error ? error.message : "未知错误"}
            </div>
          )}

          {isLoading ? (
            <div className="py-8 text-center text-sm text-text-secondary">加载中...</div>
          ) : (
            <div className="overflow-x-auto overscroll-x-contain">
              <table className="data-table w-full">
                <thead>
                  <tr>
                    {visibleColumns.map((column) => (
                      <th key={column}>{column}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {(data?.items ?? []).map((record: DbcRecordRow) => (
                    <tr
                      key={`${record._record_id}-${record._index}`}
                      className={cn(
                        "cursor-pointer",
                        recordId === record._record_id && "bg-accent-soft",
                      )}
                      onClick={() =>
                        setRecordId((prev) =>
                          prev === record._record_id ? null : record._record_id,
                        )
                      }
                    >
                      {visibleColumns.map((column) => (
                        <td
                          key={column}
                          className={cn(
                            "max-w-48 truncate text-xs",
                            column === "ID" && "font-mono text-text-primary",
                          )}
                          title={formatValue(record[column])}
                        >
                          {formatValue(record[column])}
                        </td>
                      ))}
                    </tr>
                  ))}
                  {(data?.items ?? []).length === 0 && (
                    <tr>
                      <td
                        colSpan={Math.max(1, visibleColumns.length)}
                        className="py-8 text-center text-text-secondary"
                      >
                        无匹配记录
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {data && data.total > 0 && (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm">
              <span className="text-text-tertiary">
                共 {data.total} 条 · 第 {page} / {totalPages} 页
              </span>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setPage(1)}
                  disabled={page <= 1}
                >
                  第一页
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  disabled={page <= 1}
                >
                  上一页
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  disabled={page >= totalPages}
                >
                  下一页
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setPage(totalPages)}
                  disabled={page >= totalPages}
                >
                  最后一页
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {recordId !== null && (
        <MpqRecordDetailCard archive={archive} path={path} recordId={recordId} />
      )}
    </div>
  );
}
