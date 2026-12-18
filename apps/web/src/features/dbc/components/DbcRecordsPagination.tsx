import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from "lucide-react";

interface DbcRecordsPaginationProps {
  total: number;
  page: number;
  totalPages: number;
  applied: { field: string; op: string; value: string } | null;
  onPageChange: (page: number) => void;
}

export function DbcRecordsPagination({
  total,
  page,
  totalPages,
  applied,
  onPageChange,
}: DbcRecordsPaginationProps) {
  return (
    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm">
      <span className="text-text-tertiary">
        共 {total} 条{applied && `（${applied.field} ${applied.op} ${applied.value}）`}
      </span>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onPageChange(1)}
          disabled={page <= 1}
        >
          <ChevronsLeft className="h-4 w-4" /> 第一页
        </button>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onPageChange(Math.max(1, page - 1))}
          disabled={page <= 1}
        >
          <ChevronLeft className="h-4 w-4" /> 上一页
        </button>
        <span className="text-xs text-text-secondary">
          {page} / {totalPages}
        </span>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onPageChange(Math.min(totalPages, page + 1))}
          disabled={page >= totalPages}
        >
          下一页 <ChevronRight className="h-4 w-4" />
        </button>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => onPageChange(totalPages)}
          disabled={page >= totalPages}
        >
          最后一页 <ChevronsRight className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
