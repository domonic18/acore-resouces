import { SpecialFeatureBadge } from "@/features/resources/components/badges/SpecialFeatureBadge";
import { resourceFeatures } from "@/shared/resourceTypes";
import type { Resource } from "@/shared/types";

export function SpecialFeatureBadges({ resource }: { resource: Resource }) {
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
        <span className="badge badge-gray" title={features.slice(2).join("、")}>
          +{rest}
        </span>
      )}
    </div>
  );
}
