import { cn } from "@/shared/utils";
import { RESOURCE_TYPE_REGISTRY } from "@/shared/resource-types";
import type { Resource } from "@/shared/types";

interface ResourceTypeBadgeProps {
  resource: Resource;
}

export function ResourceTypeBadge({ resource }: ResourceTypeBadgeProps) {
  const meta = RESOURCE_TYPE_REGISTRY[resource.resource_type];
  const label =
    resource.resource_type === "mount"
      ? resource.mount_type || meta.label
      : meta.label;
  return (
    <span className={cn("badge", meta.badgeClass)} title={label}>
      {label}
    </span>
  );
}
