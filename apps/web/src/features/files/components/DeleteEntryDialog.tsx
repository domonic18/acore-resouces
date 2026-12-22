import { useState } from "react";
import { Dialog } from "@/shared/components/ui/Dialog";
import type { FileImpact } from "@/shared/types";
import type { FileTreeNode } from "@/shared/files";
import { FileRefList } from "./FileRefList";

interface DeleteEntryDialogProps {
  node: FileTreeNode;
  impact: FileImpact | undefined;
  impactError: string | null;
  pending: boolean;
  error: string | null;
  onClose: () => void;
  /** acknowledge：用户已勾选知悉引用失效（存在引用时后端要求） */
  onConfirm: (acknowledge: boolean) => void;
}

export function DeleteEntryDialog({
  node,
  impact,
  impactError,
  pending,
  error,
  onClose,
  onConfirm,
}: DeleteEntryDialogProps) {
  const [acknowledged, setAcknowledged] = useState(false);
  const references = impact?.references ?? [];
  const deleteAllowed = impact !== undefined && impact.delete_allowed;
  const canConfirm = deleteAllowed && (references.length === 0 || acknowledged);

  return (
    <Dialog
      open
      onClose={onClose}
      title="删除条目"
      subtitle={node.path}
      size="sm"
      footer={
        <div className="flex justify-end gap-2">
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={pending}>
            取消
          </button>
          <button
            type="button"
            className="btn btn-danger"
            disabled={!canConfirm || pending}
            onClick={() => onConfirm(references.length > 0)}
          >
            {pending ? "处理中…" : "移入回收站"}
          </button>
        </div>
      }
    >
      <div className="flex flex-col gap-3">
        <p className="text-sm text-text-secondary">
          将把 {node.type === "directory" ? "目录" : "文件"}{" "}
          <span className="text-text-primary">{node.name}</span> 移入工作区回收站{" "}
          <code className="rounded bg-bg-hover px-1 text-xs">workspace/trash/&lt;时间戳&gt;/…</code>
          ，保留原相对路径，可手工找回。
        </p>
        {impact === undefined && impactError === null && (
          <p className="text-xs text-text-tertiary">正在检查资源引用…</p>
        )}
        {impactError && (
          <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
            影响检查失败：{impactError}
          </div>
        )}
        {impact && !deleteAllowed && (
          <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
            {impact.delete_block_reason}
          </div>
        )}
        {impact && deleteAllowed && references.length > 0 && (
          <>
            <p className="text-xs text-danger">
              以下 {references.length} 处资源 YAML 仍引用该路径。删除不会改写
              YAML，这些资源将出现资产缺失：
            </p>
            <FileRefList references={references} />
            <label className="flex cursor-pointer items-start gap-2 text-sm text-text-primary">
              <input
                type="checkbox"
                className="mt-0.5 accent-accent"
                checked={acknowledged}
                onChange={(e) => setAcknowledged(e.target.checked)}
              />
              我已知悉以上资源引用将失效
            </label>
          </>
        )}
        {error && (
          <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
            {error}
          </div>
        )}
      </div>
    </Dialog>
  );
}
