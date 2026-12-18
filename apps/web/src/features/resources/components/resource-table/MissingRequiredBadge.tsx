import { getMissingRequiredFields } from "@/features/resources/requiredFields";
import type { Resource } from "@/shared/types";

export function MissingRequiredBadge({ resource }: { resource: Resource }) {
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
