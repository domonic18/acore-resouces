import { Trash2 } from "lucide-react";
import { useDistBatchDelete } from "@/features/dist/hooks/useDist";
import { Dialog } from "@/shared/components/ui/Dialog";

export function OfflineDialog({ batch, onClose }: { batch: string; onClose: () => void }) {
  const mutation = useDistBatchDelete();
  return (
    <Dialog
      open
      onClose={onClose}
      title="下线补丁批次"
      subtitle={`批次 ${batch}`}
      size="sm"
      footer={
        <div className="flex justify-end gap-2">
          <button
            type="button"
            className="btn btn-sm"
            onClick={onClose}
            disabled={mutation.isPending}
          >
            取消
          </button>
          <button
            type="button"
            className="btn btn-sm btn-danger"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate(batch, { onSuccess: onClose })}
          >
            <Trash2 className="h-3.5 w-3.5" />
            {mutation.isPending ? "下线中..." : "确认下线"}
          </button>
        </div>
      }
    >
      <div className="space-y-3 text-sm">
        <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
          下线会删除该批次的补丁文件与元数据，玩家将<b>无法再下载</b>，
          已经下载到本地的客户端不受影响。这一步<b>不可撤销</b>。
        </div>
        {mutation.isError && (
          <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
            下线失败：
            {mutation.error instanceof Error ? mutation.error.message : "未知错误"}
          </div>
        )}
      </div>
    </Dialog>
  );
}
