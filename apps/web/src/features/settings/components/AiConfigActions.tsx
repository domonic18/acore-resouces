import { KeyRound, Loader2, Plug, Save } from "lucide-react";

interface AiConfigActionsProps {
  canWrite: boolean;
  saveDisabled: boolean;
  savePending: boolean;
  testPending: boolean;
  configured: boolean;
  apiKeyMasked: string | null | undefined;
  onSave: () => void;
  onTest: () => void;
}

export function AiConfigActions({
  canWrite,
  saveDisabled,
  savePending,
  testPending,
  configured,
  apiKeyMasked,
  onSave,
  onTest,
}: AiConfigActionsProps) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        className="btn btn-primary"
        onClick={onSave}
        title={canWrite ? undefined : "仅管理员可修改 AI 配置"}
        disabled={saveDisabled}
      >
        {savePending ? (
          <>
            <Loader2 className="h-4 w-4 animate-spin" /> 保存中...
          </>
        ) : (
          <>
            <Save className="h-4 w-4" /> 保存配置
          </>
        )}
      </button>
      <button
        type="button"
        className="btn btn-sm"
        onClick={onTest}
        disabled={testPending || !configured}
        title={configured ? "向端点发送最小请求验证连通性" : "请先保存配置"}
      >
        {testPending ? (
          <>
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> 测试中...
          </>
        ) : (
          <>
            <Plug className="h-3.5 w-3.5" /> 测试连接
          </>
        )}
      </button>
      {apiKeyMasked && (
        <span className="flex min-w-0 items-center gap-1 break-all font-mono text-[11px] text-text-tertiary sm:ml-auto">
          <KeyRound className="h-3 w-3 shrink-0" /> {apiKeyMasked}
        </span>
      )}
    </div>
  );
}
