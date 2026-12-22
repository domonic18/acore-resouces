/** 资源目录节点的文件类型判定与父路径工具（纯函数）。 */

import type { FileTreeNode } from "@/shared/files";

export function getParentPath(path: string): string {
  const idx = path.lastIndexOf("/");
  return idx > 0 ? path.slice(0, idx) : "";
}

export function getBaseName(path: string): string {
  return path.slice(path.lastIndexOf("/") + 1);
}

export function isBlp(node: FileTreeNode): boolean {
  return node.name.toLowerCase().endsWith(".blp");
}

export function isImage(node: FileTreeNode): boolean {
  return /\.(png|jpg|jpeg|webp|gif|blp)$/i.test(node.name);
}

export function isM2(node: FileTreeNode): boolean {
  return node.name.toLowerCase().endsWith(".m2");
}
