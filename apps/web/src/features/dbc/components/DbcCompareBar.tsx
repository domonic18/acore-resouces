import { Eye, X } from "lucide-react";

interface DbcCompareBarProps {
  compareA: number | null;
  compareB: number | null;
  onOpenCompare: () => void;
  onClearCompare: () => void;
}

export function DbcCompareBar({
  compareA,
  compareB,
  onOpenCompare,
  onClearCompare,
}: DbcCompareBarProps) {
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2 rounded-md border border-border bg-bg-surface px-3 py-2 text-xs">
      {compareA == null && compareB == null ? (
        <span className="text-text-secondary">
          对比模式：点击两条记录分别设为 A / B，选定后自动对比
        </span>
      ) : (
        <>
          <span className="badge badge-blue">A</span>
          <span className="font-mono">{compareA != null ? `#${compareA}` : "—"}</span>
          <span className="text-text-tertiary">vs</span>
          <span className="badge badge-blue">B</span>
          <span className="font-mono">{compareB != null ? `#${compareB}` : "—"}</span>
          <span className="flex flex-wrap items-center gap-2">
            {compareA != null && compareB != null && (
              <button type="button" className="btn btn-sm" onClick={onOpenCompare}>
                <Eye className="h-3.5 w-3.5" /> 查看对比
              </button>
            )}
            <button
              type="button"
              className="btn btn-sm"
              onClick={onClearCompare}
              title="清除已指定的对比项"
            >
              <X className="h-3.5 w-3.5" /> 清除
            </button>
          </span>
        </>
      )}
    </div>
  );
}
