import { useCallback, useMemo, useState } from "react";
import { X } from "lucide-react";
import { FolderTree } from "@/features/files/components/FolderTree";
import { FilePreviewPanel } from "@/features/files/components/FilePreviewPanel";
import { FileContextMenu } from "@/features/files/components/FileContextMenu";
import { RenameEntryDialog } from "@/features/files/components/RenameEntryDialog";
import { DeleteEntryDialog } from "@/features/files/components/DeleteEntryDialog";
import { useFileTree } from "@/features/files/hooks/useFileTree";
import { useTreeViewState } from "@/features/files/hooks/useTreeViewState";
import { useFileImpact } from "@/features/files/hooks/useFileImpact";
import { useFileEntryActions } from "@/features/files/hooks/useFileEntryActions";
import { useSelectedFileRestore } from "@/features/files/hooks/useSelectedFileRestore";
import { useCanWrite } from "@/features/auth/hooks/useAuth";
import {
  EMPTY_SELECTION,
  nextSelection,
  pruneSelection,
  remapSelection,
} from "@/features/files/lib/selection";
import type { FileSelection } from "@/features/files/lib/selection";
import { cn } from "@/shared/utils";
import type { FileRoot, FileTreeNode } from "@/shared/files";

const ROOT_OPTIONS = [
  { value: "sources" as const, label: "资源目录" },
  { value: "resources" as const, label: "数据目录" },
];

const DEPTH_OPTIONS = [
  { value: 1, label: "1 层" },
  { value: 2, label: "2 层" },
  { value: 3, label: "3 层" },
];

const SELECT_CLASS =
  "h-9 rounded-md border border-border bg-bg-surface px-3 text-sm text-text-primary";

export function ResourceFolderPage() {
  const [root, setRoot] = useState<FileRoot>("sources");
  const [depth, setDepth] = useState(2);
  const [selection, setSelection] = useState<FileSelection>(EMPTY_SELECTION);
  // 删除 / 重命名只对资源目录开放，且仅管理员
  const canWrite = useCanWrite();
  const writable = root === "sources" && canWrite;

  const { data, isLoading, error } = useFileTree(root, depth);

  const topLevelDirs = useMemo(
    () =>
      data?.children?.filter((child) => child.type === "directory").map((child) => child.path) ??
      [],
    [data],
  );
  const treeState = useTreeViewState(root, topLevelDirs);
  const { select } = treeState;

  const handleRestored = useCallback(
    (node: FileTreeNode | null) => {
      if (node === null) {
        select(null);
        return;
      }
      // 选中项已指向同一路径（如改名后已跟随）则保留，避免清掉贴图覆盖
      setSelection((current) =>
        current.file?.path === node.path ? current : { file: node, texture: null },
      );
    },
    [select],
  );
  useSelectedFileRestore(root, treeState.state.selectedPath, handleRestored);

  const actions = useFileEntryActions(root, treeState, {
    onSelectionRenamed: (oldPath, newPath) =>
      setSelection((current) => remapSelection(current, oldPath, newPath)),
    onSelectionDeleted: (removedPath) =>
      setSelection((current) => pruneSelection(current, removedPath)),
  });

  const activeNode = actions.menu?.node ?? actions.dialog?.node ?? null;
  const impactQuery = useFileImpact(root, writable ? (activeNode?.path ?? null) : null);
  const dialog = actions.dialog;

  function handleRootChange(value: FileRoot) {
    setRoot(value);
    setSelection(EMPTY_SELECTION);
  }

  function handleSelectFile(node: FileTreeNode) {
    setSelection((current) => nextSelection(current, node));
    select(node.path);
  }

  return (
    <div className="content">
      <header className="topbar">
        <h1 className="page-title">资源目录</h1>
        <div className="topbar-actions">
          <select
            className={SELECT_CLASS}
            value={root}
            onChange={(e) => handleRootChange(e.target.value as FileRoot)}
          >
            {ROOT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <select
            className={SELECT_CLASS}
            value={depth}
            onChange={(e) => setDepth(Number(e.target.value))}
          >
            {DEPTH_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </header>

      {actions.notice && (
        <div
          role="status"
          className={cn(
            "mb-3 flex items-start justify-between gap-3 rounded-md border px-3 py-2 text-xs",
            actions.notice.tone === "success"
              ? "border-success/30 bg-success/10 text-success"
              : "border-danger/30 bg-danger/10 text-danger",
          )}
        >
          <span className="break-all">{actions.notice.text}</span>
          <button
            type="button"
            className="btn btn-icon btn-sm btn-ghost shrink-0"
            onClick={actions.dismissNotice}
            aria-label="关闭通知"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      <div className="grid gap-4 lg:h-[calc(100vh-128px)] lg:min-h-[600px] lg:grid-cols-[320px_1fr] lg:gap-5">
        <div className="viewer-panel flex max-h-[45vh] flex-col overflow-hidden lg:max-h-none">
          <div className="panel-header">{root === "sources" ? "资源文件夹" : "数据文件夹"}</div>
          <div className="panel-body overflow-y-auto p-2">
            {isLoading && <p className="text-text-secondary">加载中...</p>}
            {error && (
              <p className="text-danger">{error instanceof Error ? error.message : "加载失败"}</p>
            )}
            {data && data.children && (
              <FolderTree
                nodes={data.children}
                root={root}
                selectedPath={treeState.state.selectedPath ?? undefined}
                onSelectFile={handleSelectFile}
                isExpanded={treeState.isExpanded}
                onToggle={treeState.toggle}
                onEntryMenu={writable ? actions.openMenu : undefined}
              />
            )}
            {data && !data.children?.length && <p className="text-text-secondary">暂无文件</p>}
          </div>
        </div>

        <div className="viewer-panel flex h-[55vh] flex-col overflow-hidden lg:h-auto">
          <FilePreviewPanel selection={selection} />
        </div>
      </div>

      {actions.menu && (
        <FileContextMenu
          menu={actions.menu}
          impact={impactQuery.data}
          impactError={impactQuery.error?.message ?? null}
          onClose={actions.closeMenu}
          onRename={actions.openRename}
          onDelete={actions.openDelete}
        />
      )}

      {dialog?.kind === "rename" && (
        <RenameEntryDialog
          key={dialog.node.path}
          node={dialog.node}
          impact={impactQuery.data}
          pending={actions.renameMutation.isPending}
          error={actions.renameMutation.error?.message ?? null}
          onClose={actions.closeDialog}
          onSubmit={(newName) => actions.rename(dialog.node.path, newName)}
        />
      )}

      {dialog?.kind === "delete" && (
        <DeleteEntryDialog
          key={dialog.node.path}
          node={dialog.node}
          impact={impactQuery.data}
          impactError={impactQuery.error?.message ?? null}
          pending={actions.deleteMutation.isPending}
          error={actions.deleteMutation.error?.message ?? null}
          onClose={actions.closeDialog}
          onConfirm={(acknowledge) => actions.remove(dialog.node.path, acknowledge)}
        />
      )}
    </div>
  );
}
