import { SectionCard } from "@/features/resources/components/form/SectionCard";
import { cn } from "@/shared/utils";
import { useResourceRelationships } from "../../hooks/useResourceRelationships";
import { RelationshipChain } from "./RelationshipChain";

interface RelationshipCheckSectionProps {
  resourceType: string;
  resourceId: number;
  liveDbc?: Record<string, unknown>;
  liveDb?: Record<string, unknown>;
  compact?: boolean;
}

/** 关联校验结果列表：规则与判定来自后端，表单实时值会就地重新求值。 */
export function RelationshipCheckSection({
  resourceType,
  resourceId,
  liveDbc,
  liveDb,
  compact,
}: RelationshipCheckSectionProps) {
  const { results, overallStatus, isLoading } = useResourceRelationships(
    resourceType,
    resourceId,
    liveDbc,
    liveDb,
  );

  const statusBadge =
    overallStatus === "ok"
      ? "badge-success"
      : overallStatus === "mismatch"
        ? "badge-danger"
        : "badge-gray";

  return (
    <SectionCard title="关联校验" compact={compact}>
      <div className="mb-3 flex items-center gap-2">
        <span className={cn("badge", statusBadge)}>
          {overallStatus === "ok"
            ? "全部一致"
            : overallStatus === "mismatch"
              ? "存在不一致"
              : "存在缺失"}
        </span>
        <span className="text-xs text-text-tertiary">
          {isLoading ? "加载中..." : `${results.length} 组关键关联`}
        </span>
      </div>
      <div className="space-y-3">
        {results.map((result) => (
          <RelationshipChain key={result.rule.key} result={result} />
        ))}
      </div>
    </SectionCard>
  );
}
