import type { DistBatchMeta, DistTreeNode } from "@/shared/dist";

export interface BatchEntry {
  meta: DistBatchMeta;
  mpqPath: string | null;
}

export function collectBatches(root: DistTreeNode | undefined): BatchEntry[] {
  if (!root) return [];
  return root.children
    .filter(
      (node): node is DistTreeNode & { meta: DistBatchMeta } =>
        node.type === "dir" && node.meta !== null && "patch_number" in node.meta,
    )
    .map((node) => ({
      meta: node.meta,
      mpqPath: node.children.find((child) => child.name.endsWith(".mpq"))?.path ?? null,
    }))
    .sort((a, b) => (b.meta.patch_number ?? 0) - (a.meta.patch_number ?? 0));
}

/** 批次目录名 20261123_043339 → 2026-11-23 04:33:39 */
export function formatBatchStamp(batch: string): string {
  const m = /^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})$/.exec(batch);
  return m ? `${m[1]}-${m[2]}-${m[3]} ${m[4]}:${m[5]}:${m[6]}` : "";
}

export function batchStamp(meta: DistBatchMeta): string {
  return formatBatchStamp(meta.batch) || (meta.generated_at ?? "").slice(0, 10);
}
