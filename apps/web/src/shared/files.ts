import { apiFetch, apiGetJson } from "@/shared/api";
import type { FileDeleteResult, FileImpact, FileRenameResult } from "@/shared/types";

export interface FileTreeNode {
  name: string;
  path: string;
  type: "directory" | "file";
  children?: FileTreeNode[];
  truncated?: boolean;
}

export type FileRoot = "sources" | "resources";

/** 去掉树节点路径的根前缀（sources/mounts/x → mounts/x）：文件接口以根相对路径寻址 */
export function stripRootPrefix(root: FileRoot, path: string): string {
  return path.replace(new RegExp(`^${root}/`), "");
}

export function getFileTree(root: FileRoot = "sources", depth: number = 2): Promise<FileTreeNode> {
  return apiGetJson(`/api/files/tree?root=${root}&depth=${depth}`);
}

export function getFileTreeChildren(
  root: FileRoot,
  path: string,
  depth: number = 1,
): Promise<FileTreeNode> {
  return apiGetJson(
    `/api/files/tree/${root}?path=${encodeURIComponent(stripRootPrefix(root, path))}&depth=${depth}`,
  );
}

export function getFileImpact(root: FileRoot, path: string): Promise<FileImpact> {
  return apiGetJson(
    `/api/files/${root}/impact?path=${encodeURIComponent(stripRootPrefix(root, path))}`,
  );
}

export function renameFileEntry(
  root: FileRoot,
  path: string,
  newName: string,
): Promise<FileRenameResult> {
  return postFileEntry<FileRenameResult>(`/api/files/${root}/rename`, {
    path: stripRootPrefix(root, path),
    new_name: newName,
  });
}

export function deleteFileEntry(
  root: FileRoot,
  path: string,
  acknowledge: boolean,
): Promise<FileDeleteResult> {
  return postFileEntry<FileDeleteResult>(`/api/files/${root}/delete`, {
    path: stripRootPrefix(root, path),
    acknowledge,
  });
}

function postFileEntry<T>(url: string, body: Record<string, unknown>): Promise<T> {
  return apiFetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then((res) => res.json() as Promise<T>);
}

const TYPE_MAP: Record<string, string> = {
  mounts: "mount",
  pets: "pet",
  npcs: "npc",
  costumes: "costume",
};

export function parseModelPath(path: string): { resourceType: string; modelFolder: string } | null {
  const parts = path.split("/");
  if (parts.length < 4) return null;
  const type = TYPE_MAP[parts[1] ?? ""];
  if (!type) return null;
  return { resourceType: type, modelFolder: parts[2] ?? "" };
}
