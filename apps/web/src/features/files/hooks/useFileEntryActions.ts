import { useCallback, useState } from "react";
import type { FileRoot, FileTreeNode } from "@/shared/files";
import type { FileRenameResult } from "@/shared/types";
import { useFileEntryMutations } from "./useFileEntryMutations";
import type { TreeViewStateApi } from "./useTreeViewState";

export interface EntryMenuState {
  node: FileTreeNode;
  x: number;
  y: number;
}

export type EntryDialogState =
  { kind: "rename"; node: FileTreeNode } | { kind: "delete"; node: FileTreeNode };

export interface EntryNotice {
  tone: "success" | "danger";
  text: string;
}

interface SelectionCallbacks {
  /** 条目（或其祖先目录）改名后通知页面：路径均为带根前缀的树路径 */
  onSelectionRenamed?: (oldPath: string, newPath: string) => void;
  /** 条目移入回收站后通知页面：清掉落在其下的选中项 / 预览 */
  onSelectionDeleted?: (removedPath: string) => void;
}

function describeRename(result: FileRenameResult): EntryNotice {
  if (result.failed.length > 0) {
    const details = result.failed
      .map((failure) => `${failure.resource_type} #${failure.resource_id}（${failure.error}）`)
      .join("；");
    return {
      tone: "danger",
      text: `已改名为 ${result.new_path}，但 ${result.failed.length} 个资源的 YAML 引用更新失败：${details}`,
    };
  }
  const updated = result.updated.length > 0 ? `，同步更新 ${result.updated.length} 处资源引用` : "";
  return { tone: "success", text: `已改名为 ${result.new_path}${updated}` };
}

/**
 * 资源目录条目的右键菜单 / 对话框 / 结果通知，串起影响查询、重命名与删除 mutation，
 * 成功后同步树视图状态（改名改前缀、删除剔除）并通知页面跟随选中项。
 */
export function useFileEntryActions(
  root: FileRoot,
  treeState: TreeViewStateApi,
  callbacks: SelectionCallbacks,
) {
  const [menu, setMenu] = useState<EntryMenuState | null>(null);
  const [dialog, setDialog] = useState<EntryDialogState | null>(null);
  const [notice, setNotice] = useState<EntryNotice | null>(null);

  const { renameMutation, deleteMutation } = useFileEntryMutations(root, {
    onRenamed: (result) => {
      const oldPath = `${root}/${result.old_path}`;
      const newPath = `${root}/${result.new_path}`;
      treeState.renamed(oldPath, newPath);
      callbacks.onSelectionRenamed?.(oldPath, newPath);
      setDialog(null);
      setNotice(describeRename(result));
    },
    onDeleted: (result) => {
      const removedPath = `${root}/${result.path}`;
      treeState.deleted(removedPath);
      callbacks.onSelectionDeleted?.(removedPath);
      setDialog(null);
      setNotice({ tone: "success", text: `已移入回收站：${result.trash_path}` });
    },
  });

  const openMenu = useCallback((node: FileTreeNode, x: number, y: number) => {
    setMenu({ node, x, y });
  }, []);
  const closeMenu = useCallback(() => setMenu(null), []);

  function openRename(node: FileTreeNode) {
    renameMutation.reset();
    setMenu(null);
    setDialog({ kind: "rename", node });
  }

  function openDelete(node: FileTreeNode) {
    deleteMutation.reset();
    setMenu(null);
    setDialog({ kind: "delete", node });
  }

  function closeDialog() {
    setDialog(null);
  }

  return {
    menu,
    dialog,
    notice,
    renameMutation,
    deleteMutation,
    openMenu,
    closeMenu,
    openRename,
    openDelete,
    closeDialog,
    rename: (path: string, newName: string) => renameMutation.mutate({ path, newName }),
    remove: (path: string, acknowledge: boolean) => deleteMutation.mutate({ path, acknowledge }),
    dismissNotice: () => setNotice(null),
  };
}

export type FileEntryActions = ReturnType<typeof useFileEntryActions>;
