import { formatBytes } from "@/shared/format";
import type { DistBatchMeta } from "@/shared/dist";
import { batchStamp } from "../lib/batches";

export function MetaChips({ meta }: { meta: DistBatchMeta }) {
  return (
    <div className="patch-meta">
      <span className="meta-chip">🗓 {batchStamp(meta)}</span>
      {meta.size_bytes != null && (
        <span className="meta-chip">📦 {formatBytes(meta.size_bytes)}</span>
      )}
      {meta.file_count != null && <span className="meta-chip">{meta.file_count} 个文件</span>}
      {meta.mount_count != null && <span className="meta-chip">🐎 {meta.mount_count} 只坐骑</span>}
    </div>
  );
}
