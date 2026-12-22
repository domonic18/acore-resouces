import { CheckCircle2, ChevronDown, Circle, CircleDot } from "lucide-react";
import { PatchPreviewSummary } from "./PatchPreviewSummary";
import {
  FLOW_AUTOMATION_LABELS,
  FLOW_PHASE_LABELS,
  PATCH_FLOW_STEPS,
  getFlowStep,
  type FlowStepStatus,
} from "@/features/resources/lib/patchFlow";
import { cn } from "@/shared/utils";
import type { ResourceFlowState } from "@/shared/types";

interface ResourceFlowCardProps {
  flow: ResourceFlowState;
  resourceType: string;
  resourceId: number;
  /** 预检结果走 admin 专属路由，viewer 只看流程状态 */
  canWrite: boolean;
}

const STATUS_ICON: Record<FlowStepStatus, typeof Circle> = {
  done: CheckCircle2,
  active: CircleDot,
  pending: Circle,
  blocked: Circle,
};

const STATUS_CLASS: Record<FlowStepStatus, string> = {
  done: "text-success",
  active: "text-accent",
  pending: "text-text-tertiary",
  blocked: "text-danger",
};

const HEADLINE: Record<"done" | "blocked" | "active", { className: string; label: string }> = {
  done: { className: "badge-success", label: "已完成验收" },
  blocked: { className: "badge-danger", label: "受阻" },
  active: { className: "badge-blue", label: "进行中" },
};

/**
 * 生产流程卡：只读观测，不做任何人工流程操作。
 *
 * 首屏只给结论——当前在第几步、当前步的判定文案、补丁预检是否通过（admin）；
 * 9 步明细收在折叠区。各步状态由后端推导（GET /api/resources/{type}/{id}/flow），
 * 步骤目录来自 patchFlow.ts 的 PATCH_FLOW_STEPS 单一常量，前端不做判定。
 */
export function ResourceFlowCard({
  flow,
  resourceType,
  resourceId,
  canWrite,
}: ResourceFlowCardProps) {
  const currentStep = getFlowStep(flow.current_step_id);
  const phaseLabel = currentStep ? FLOW_PHASE_LABELS[currentStep.phase] : "";
  const steps = flow.steps ?? [];
  const currentState = steps.find((s) => s.step_id === flow.current_step_id);
  const headline = flow.completed
    ? HEADLINE.done
    : currentState?.status === "blocked"
      ? HEADLINE.blocked
      : HEADLINE.active;

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div className="card-title">生产流程</div>
          <div className="card-subtitle">
            第 {flow.current_step_index} / {PATCH_FLOW_STEPS.length} 步
            {currentStep ? ` · ${currentStep.title}` : ""}
            {phaseLabel ? ` · ${phaseLabel}` : ""}
          </div>
        </div>
        <span className={cn("badge", headline.className)}>{headline.label}</span>
      </div>

      <div className="card-body space-y-3">
        {!flow.completed && currentState?.message && (
          <div className="text-xs text-text-secondary">
            <span className="font-medium text-text-primary">{currentStep?.title}</span>
            <span className="mx-1.5 text-text-tertiary">·</span>
            {currentState.message}
          </div>
        )}

        {flow.completed && (
          <div className="flex items-center gap-2 rounded-md border border-success/30 bg-success/10 px-3 py-2 text-xs text-success">
            <CheckCircle2 className="h-3.5 w-3.5" />
            该资源已走完全部流程并通过验收。
          </div>
        )}

        {canWrite && <PatchPreviewSummary resourceType={resourceType} resourceId={resourceId} />}

        <details className="group rounded-md border border-border">
          <summary className="flex cursor-pointer select-none items-center gap-2 px-3 py-2 text-xs font-medium text-text-secondary list-none [&::-webkit-details-marker]:hidden">
            <ChevronDown className="h-3.5 w-3.5 shrink-0 text-text-tertiary transition-transform duration-200 group-open:rotate-180" />
            全部 {PATCH_FLOW_STEPS.length} 步明细
          </summary>
          <ol className="space-y-1 border-t border-border px-3 py-2">
            {PATCH_FLOW_STEPS.map((step) => {
              const state = steps.find((s) => s.step_id === step.id);
              const status: FlowStepStatus = state?.status ?? "pending";
              const Icon = STATUS_ICON[status];
              return (
                <li key={step.id} className="flex items-start gap-2 text-sm">
                  <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", STATUS_CLASS[status])} />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={cn(
                          status === "done"
                            ? "text-text-secondary"
                            : status === "active"
                              ? "font-medium text-text-primary"
                              : "text-text-tertiary",
                        )}
                      >
                        {step.index}. {step.title}
                      </span>
                      <span className="badge badge-gray">
                        {FLOW_AUTOMATION_LABELS[step.automation]}
                      </span>
                    </div>
                    {state?.message && (
                      <div className="text-xs text-text-tertiary">{state.message}</div>
                    )}
                    {status === "active" && (
                      <div className="text-xs text-text-secondary">{step.summary}</div>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        </details>
      </div>
    </div>
  );
}
