import { useEffect, useState } from "react";
import type { FileRoot, FileTreeNode } from "@/shared/files";
import { getParentPath } from "../lib/fileTypes";
import { useFileTreeChildren } from "./useFileTreeChildren";

/**
 * 把持久化的选中路径还原为文件节点：拉取其父目录的子节点（与树的懒加载共用查询缓存），
 * 命中则交给页面设为选中项，未命中（文件已不在）则通知页面清空选中。
 * 目标按根冻结在切根时的持久化路径：之后用户点击自行维护选中项，不再触发父目录拉取。
 */
export function useSelectedFileRestore(
  root: FileRoot,
  selectedPath: string | null,
  onRestored: (node: FileTreeNode | null) => void,
): void {
  const [target, setTarget] = useState(() => ({ root, path: selectedPath }));
  if (target.root !== root) {
    setTarget({ root, path: selectedPath });
  }

  const parent = target.path === null ? null : getParentPath(target.path);
  const { data } = useFileTreeChildren(root, parent ?? "", parent !== null);
  const hit = data?.children?.find((child) => child.path === target.path) ?? null;

  useEffect(() => {
    if (parent === null || !data) return;
    onRestored(hit);
  }, [parent, data, hit, onRestored]);
}
