import { Trash2 } from "lucide-react";
import { formatBytes } from "@/shared/format";
import { batchStamp, type BatchEntry } from "../lib/batches";
import { Md5Chip } from "./Md5Chip";

interface HistoryRowProps {
  entry: BatchEntry;
  isAdmin: boolean;
  onDownload: (path: string) => void;
  onChangelog: (batch: string) => void;
  onOffline: (batch: string) => void;
}

export function HistoryRow({ entry, isAdmin, onDownload, onChangelog, onOffline }: HistoryRowProps) {
  const meta = entry.meta;
  const downloadable = entry.mpqPath !== null;
  return (
    <div className="history-row">
      <span className="hist-number">#{meta.patch_number ?? "?"}</span>
      <div className="hist-main min-w-0">
        {downloadable ? (
          <button
            type="button"
            className="hist-name"
            onClick={() => entry.mpqPath && onDownload(entry.mpqPath)}
          >
            {entry.mpqPath?.split("/").pop()}
          </button>
        ) : (
          <span className="hist-name">{meta.patch_file ?? meta.batch}</span>
        )}
        <div className="hist-meta">
          <span className="hist-chip">🗓 {batchStamp(meta)}</span>
          {meta.size_bytes != null && (
            <span className="hist-chip">📦 {formatBytes(meta.size_bytes)}</span>
          )}
        </div>
        {meta.md5 && <Md5Chip md5={meta.md5} compact />}
      </div>
      <div className="hist-actions">
        {downloadable && (
          <button
            type="button"
            className="hist-btn"
            title="下载补丁"
            onClick={() => entry.mpqPath && onDownload(entry.mpqPath)}
          >
            ⬇
          </button>
        )}
        {meta.has_changelog && (
          <button
            type="button"
            className="hist-btn"
            title="更新公告"
            onClick={() => onChangelog(meta.batch)}
          >
            📜
          </button>
        )}
        {isAdmin && (
          <button
            type="button"
            className="hist-btn"
            title="下线该批次（玩家将无法再下载）"
            onClick={() => onOffline(meta.batch)}
          >
            <Trash2 className="h-3.5 w-3.5" />
          </button>
        )}
      </div>
    </div>
  );
}
