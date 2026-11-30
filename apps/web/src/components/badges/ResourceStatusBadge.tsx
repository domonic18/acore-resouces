import { cn } from "@/shared/utils";
import {
  addedStatusLabel,
  debugStatusLabel,
} from "@/shared/resource-status";
import type { DebugStatus, Resource } from "@/shared/types";

interface ResourceStatusBadgeProps {
  resource: Resource;
  verbose?: boolean;
}

const DEBUG_DOT_CLASS: Record<DebugStatus, string> = {
  pending: "bg-warning",
  passed: "bg-success",
  failed: "bg-danger",
};

export function ResourceStatusBadge({
  resource,
  verbose = false,
}: ResourceStatusBadgeProps) {
  const debugText = debugStatusLabel(resource.debug_status);
  const fullText = `${debugText} · ${addedStatusLabel(resource.added_status)}`;

  if (verbose) {
    return (
      <span className="text-sm text-text-secondary">
        <span
          className={cn("status-dot", DEBUG_DOT_CLASS[resource.debug_status])}
        />
        {fullText}
      </span>
    );
  }

  return (
    <span
      className={cn(
        "badge",
        resource.debug_status === "passed"
          ? "badge-success"
          : resource.debug_status === "failed"
            ? "badge-danger"
            : "badge-warning",
      )}
      title={fullText}
    >
      <span
        className={cn("status-dot", DEBUG_DOT_CLASS[resource.debug_status])}
      />
      {debugText}
    </span>
  );
}
