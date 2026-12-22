/** 预览区选中状态（选中文件 + 覆盖贴图）的纯函数：点击选择、改名跟随、删除清理。 */

import type { FileTreeNode } from "@/shared/files";
import { getBaseName, getParentPath, isBlp, isM2 } from "./fileTypes";
import { isPathAtOrUnder, remapPath } from "./treeViewState";

export interface FileSelection {
  file: FileTreeNode | null;
  /** 在已选中 m2 的同目录下点选的 .blp：作为模型预览的贴图替换 */
  texture: string | null;
}

export const EMPTY_SELECTION: FileSelection = { file: null, texture: null };

/** 点击文件节点后的新选中状态：同目录 .blp 只切换贴图，其余一律换成新选中文件 */
export function nextSelection(current: FileSelection, node: FileTreeNode): FileSelection {
  if (
    isBlp(node) &&
    current.file &&
    isM2(current.file) &&
    getParentPath(current.file.path) === getParentPath(node.path)
  ) {
    return { file: current.file, texture: node.path };
  }
  return { file: node, texture: null };
}

function remapNode(node: FileTreeNode, oldPath: string, newPath: string): FileTreeNode {
  const path = remapPath(node.path, oldPath, newPath);
  return path === node.path ? node : { ...node, path, name: getBaseName(path) };
}

/** 条目（或其祖先目录）改名后，落在旧路径下的选中项与贴图一并改到新前缀 */
export function remapSelection(
  current: FileSelection,
  oldPath: string,
  newPath: string,
): FileSelection {
  return {
    file: current.file ? remapNode(current.file, oldPath, newPath) : null,
    texture: current.texture === null ? null : remapPath(current.texture, oldPath, newPath),
  };
}

/** 条目移入回收站后，落在其下的选中项与贴图清空 */
export function pruneSelection(current: FileSelection, removedPath: string): FileSelection {
  return {
    file: current.file && isPathAtOrUnder(current.file.path, removedPath) ? null : current.file,
    texture:
      current.texture && isPathAtOrUnder(current.texture, removedPath) ? null : current.texture,
  };
}
