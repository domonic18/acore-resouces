import { cn } from "@/shared/utils";
import {
  addedStatusLabel,
  debugStatusLabel,
  stageLabel,
  STAGE_BADGE_CLASS,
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
      <span className="inline-flex items-center gap-2 text-sm text-text-secondary">
        <ResourceStageBadge resource={resource} />
        <span className="inline-flex items-center gap-1.5">
          <span
            className={cn("status-dot", DEBUG_DOT_CLASS[resource.debug_status])}
          />
          {fullText}
        </span>
      </span>
    );
  }

  return (
    <span className="inline-flex items-center gap-1.5">
      <ResourceStageBadge resource={resource} />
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
    </span>
  );
}

/** 阶段徽标：由 debug/added 状态推导的展示态；发布资格只看 in_lineup */
export function ResourceStageBadge({ resource }: { resource: Resource }) {
  return (
    <span
      className={cn("badge", STAGE_BADGE_CLASS[resource.stage])}
      title={
        resource.in_lineup
          ? "在发布阵容内：patch build --release 会自动打进补丁"
          : "不在发布阵容：需调试通过且 testing/official 才随 --release 发布"
      }
    >
      {stageLabel(resource.stage)}
    </span>
  );
}
