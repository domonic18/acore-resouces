import { API_BASE, apiFetch, apiGetJson } from "@/shared/api";
import { getAccessToken } from "@/shared/token";

/** dist 树节点（与旧分发站 /api/dist/tree 同形） */
export interface DistTreeNode {
  name: string;
  path: string;
  type: "dir" | "file";
  meta: DistBatchMeta | DistFileMeta | null;
  children: DistTreeNode[];
}

export interface DistBatchMeta {
  batch: string;
  obfuscation: string | null;
  generated_at: string | null;
  mount_count: number | null;
  file_count: number | null;
  patch_number: number | null;
  patch_file: string | null;
  size_bytes: number | null;
  md5: string | null;
  sha256: string | null;
  has_mpq: boolean;
  has_changelog: boolean;
}

export interface DistFileMeta {
  size_bytes?: number;
  md5?: string | null;
  sha256?: string | null;
  patch_number?: number | null;
}

/** admin 视角批次（含未上架目录） */
export interface DistBatch extends DistBatchMeta {}

export interface DistAdminBatches {
  batches: DistBatch[];
  orphans: string[];
}

export function getDistTree(): Promise<DistTreeNode> {
  return apiGetJson<DistTreeNode>("/api/dist/tree");
}

export function getDistChangelog(
  batch: string,
): Promise<{ batch: string; changelog: string }> {
  return apiGetJson(`/api/dist/changelog/${encodeURIComponent(batch)}`);
}

/** admin：全部批次（含未上架/损坏目录与孤儿目录） */
export function getDistAdminBatches(): Promise<DistAdminBatches> {
  return apiGetJson<DistAdminBatches>("/api/dist/batches");
}

/** admin：下线批次（删除 dist 下整个批次目录，玩家立即不可见） */
export function deleteDistBatch(
  batch: string,
): Promise<{ batch: string; existed: boolean; freed_bytes: number }> {
  return apiFetch(`/api/dist/batches/${encodeURIComponent(batch)}`, {
    method: "DELETE",
  }).then(
    (res) =>
      res.json() as Promise<{
        batch: string;
        existed: boolean;
        freed_bytes: number;
      }>,
  );
}

/**
 * 玩家下载补丁：构造带 ?token= 的链接交给浏览器原生下载。
 * 不用 fetch+blob：全量包近 1GB，blob 会把整个文件读进内存，期间页面无任何
 * 反馈，内存不足或中断时还静默失败；原生下载有进度条、断点续传、零 JS 堆压力。
 * JWT 进 URL 是后端已接受的权衡（security.py ?token= 兜底，仅供下载/图片链接）。
 */
export function downloadDistFile(relativePath: string): void {
  const token = getAccessToken();
  const url = `${API_BASE}/api/dist/download/${relativePath}${token ? `?token=${encodeURIComponent(token)}` : ""}`;
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download =
    decodeURIComponent(relativePath.split("/").pop() ?? "") || "patch.mpq";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}
