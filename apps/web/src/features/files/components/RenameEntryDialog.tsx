import { useState, type FocusEvent, type FormEvent } from "react";
import { Dialog } from "@/shared/components/ui/Dialog";
import type { FileImpact } from "@/shared/types";
import type { FileTreeNode } from "@/shared/files";
import { FileRefList } from "./FileRefList";

interface RenameEntryDialogProps {
  node: FileTreeNode;
  impact: FileImpact | undefined;
  pending: boolean;
  error: string | null;
  onClose: () => void;
  onSubmit: (newName: string) => void;
}

const FORM_ID = "rename-entry-form";

export function RenameEntryDialog({
  node,
  impact,
  pending,
  error,
  onClose,
  onSubmit,
}: RenameEntryDialogProps) {
  const [name, setName] = useState(node.name);
  const trimmed = name.trim();
  const references = impact?.references ?? [];
  const renameBlocked = impact !== undefined && !impact.rename_allowed;

  // 文件只选中主名（不含扩展名）：扩展名是 M2 / 贴图链的契约，避免误改
  function handleFocus(event: FocusEvent<HTMLInputElement>) {
    const dot = node.type === "file" ? node.name.lastIndexOf(".") : -1;
    if (dot > 0) event.currentTarget.setSelectionRange(0, dot);
    else event.currentTarget.select();
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (trimmed && trimmed !== node.name) onSubmit(trimmed);
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title="重命名"
      subtitle={node.path}
      size="sm"
      footer={
        <div className="flex justify-end gap-2">
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={pending}>
            取消
          </button>
          <button
            type="submit"
            form={FORM_ID}
            className="btn btn-primary"
            disabled={pending || renameBlocked || !trimmed || trimmed === node.name}
          >
            {pending ? "保存中…" : "重命名"}
          </button>
        </div>
      }
    >
      <form id={FORM_ID} onSubmit={handleSubmit} className="flex flex-col gap-3">
        <div className="flex flex-col gap-1.5">
          <label className="form-label" htmlFor="rename-entry-name">
            新名称
          </label>
          <input
            id="rename-entry-name"
            className="form-input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            onFocus={handleFocus}
            autoFocus
            autoComplete="off"
            required
          />
        </div>
        {impact === undefined && <p className="text-xs text-text-tertiary">正在检查资源引用…</p>}
        {impact && renameBlocked && (
          <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
            {impact.rename_block_reason}
          </div>
        )}
        {impact && !renameBlocked && (
          <>
            <p className="text-xs text-text-secondary">
              {references.length > 0
                ? `将同步更新 ${references.length} 处资源引用（YAML 自动改写，旧文件名的 YAML 同步退役）：`
                : "未发现资源引用，仅改名磁盘条目。"}
            </p>
            {references.length > 0 && <FileRefList references={references} />}
          </>
        )}
        {error && (
          <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
            {error}
          </div>
        )}
      </form>
    </Dialog>
  );
}
