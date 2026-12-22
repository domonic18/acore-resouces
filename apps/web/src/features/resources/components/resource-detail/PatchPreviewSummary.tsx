import { AlertTriangle, CheckCircle2, Loader2, XCircle } from "lucide-react";
import { usePatchPreview } from "@/features/resources/hooks/usePatchFlow";

interface PatchPreviewSummaryProps {
  resourceType: string;
  resourceId: number;
}

/**
 * 补丁预检结论。
 *
 * 与 CLI `patch export` 的创建门同一计算（GET /api/patches/preview，仅 admin 可读），
 * 这里只呈现通过与否与问题清单；DBC/SQL 逐条计划以 dry-run 落盘的 plans/ 为准，不再展开。
 */
export function PatchPreviewSummary({ resourceType, resourceId }: PatchPreviewSummaryProps) {
  const query = usePatchPreview(resourceType, resourceId);

  if (query.isLoading) {
    return (
      <div className="flex items-center gap-2 text-xs text-text-tertiary">
        <Loader2 className="h-3.5 w-3.5 animate-spin" />
        正在计算补丁预检...
      </div>
    );
  }

  if (query.isError) {
    return (
      <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
        预检计算失败：{query.error instanceof Error ? query.error.message : "未知错误"}
      </div>
    );
  }

  const preview = query.data;
  if (!preview) return null;

  const issues = preview.issues ?? [];
  const errors = issues.filter((issue) => issue.severity === "error");
  const warnings = issues.filter((issue) => issue.severity === "warning");
  const dbcCount = (preview.dbc_plan.plans ?? []).length;
  const sqlCount = (preview.sql_plan.tables ?? []).length;

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {preview.ready ? (
          <span className="badge badge-success">
            <CheckCircle2 className="mr-1 h-3 w-3" />
            预检通过
          </span>
        ) : (
          <span className="badge badge-danger">
            <XCircle className="mr-1 h-3 w-3" />
            {errors.length} 个错误
          </span>
        )}
        {warnings.length > 0 && (
          <span className="badge badge-warning">
            <AlertTriangle className="mr-1 h-3 w-3" />
            {warnings.length} 个警告
          </span>
        )}
        <span className="text-text-tertiary">
          将写入 {dbcCount} 个 DBC 文件 · {sqlCount} 张 SQL 表
        </span>
      </div>

      {issues.length > 0 && (
        <ul className="space-y-1">
          {issues.map((issue) => (
            <li key={`${issue.code}-${issue.message}`} className="flex gap-1.5 text-xs">
              {issue.severity === "error" ? (
                <XCircle className="mt-0.5 h-3 w-3 shrink-0 text-danger" />
              ) : (
                <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-warning" />
              )}
              <span className="text-text-secondary">{issue.message}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
