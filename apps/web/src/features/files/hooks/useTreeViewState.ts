import { useCallback, useEffect, useState } from "react";
import {
  applyDelete,
  applyRename,
  loadTreeViewState,
  resolveExpanded,
  saveTreeViewState,
  selectPath,
  toggleExpanded,
} from "../lib/treeViewState";
import type { TreeViewState } from "../lib/treeViewState";

/**
 * 资源目录树的展开 / 选中状态：按 root 持久化在 localStorage，两个根各自独立记忆。
 *
 * expanded 为 null 表示用户从未操作过展开（缺省：顶层目录全部展开），首次切换 / 选中时才
 * 物化为显式清单；切 root 时在渲染期按 prev-prop 模式重置为该根的持久化状态。
 */
export function useTreeViewState(root: string, topLevelDirs: readonly string[]) {
  const [state, setState] = useState<TreeViewState>(() => loadTreeViewState(root));
  const [prevRoot, setPrevRoot] = useState(root);

  if (prevRoot !== root) {
    setPrevRoot(root);
    setState(loadTreeViewState(root));
  }

  useEffect(() => {
    saveTreeViewState(root, state);
  }, [root, state]);

  const expanded = resolveExpanded(state, topLevelDirs);

  const toggle = useCallback(
    (path: string) => setState((prev) => toggleExpanded(prev, path, topLevelDirs)),
    [topLevelDirs],
  );
  const select = useCallback(
    (path: string | null) => setState((prev) => selectPath(prev, path, topLevelDirs)),
    [topLevelDirs],
  );
  const renamed = useCallback(
    (oldPath: string, newPath: string) => setState((prev) => applyRename(prev, oldPath, newPath)),
    [],
  );
  const deleted = useCallback(
    (removedPath: string) => setState((prev) => applyDelete(prev, removedPath)),
    [],
  );

  return {
    state,
    isExpanded: (path: string) => expanded.has(path),
    toggle,
    select,
    renamed,
    deleted,
  };
}

export type TreeViewStateApi = ReturnType<typeof useTreeViewState>;
