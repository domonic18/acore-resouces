import { cn } from "@/shared/utils";
import type { BatchMode } from "@/shared/types";

interface BatchModeBadgeProps {
  /** null = 分层上线前构建的历史批次，按调试构建对待 */
  mode: BatchMode | null;
}

const MODE_CONF: Record<BatchMode, { label: string; className: string }> = {
  staging: { label: "调试构建", className: "badge-orange" },
  production: { label: "发布构建", className: "badge-success" },
};

const MODE_TITLE: Record<BatchMode, string> = {
  staging: "调试构建：只用于直连导入测试服，不可发布",
  production: "由 patch build --release 产出，可发布到 dist",
};

/** 批次身份徽标：只有发布构建（production）可以 publish */
export function BatchModeBadge({ mode }: BatchModeBadgeProps) {
  if (mode === null) {
    return (
      <span
        className="badge badge-gray"
        title="分层上线前构建的历史批次，按调试构建对待（不可发布）"
      >
        历史批次
      </span>
    );
  }
  const conf = MODE_CONF[mode];
  return (
    <span className={cn("badge", conf.className)} title={MODE_TITLE[mode]}>
      {conf.label}
    </span>
  );
}
