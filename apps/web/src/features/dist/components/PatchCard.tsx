import type { BatchEntry } from "../lib/batches";
import { Md5Chip } from "./Md5Chip";
import { MetaChips } from "./MetaChips";

interface PatchCardProps {
  entry: BatchEntry;
  isLatest: boolean;
  isAdmin: boolean;
  onDownload: (path: string) => void;
  onChangelog: (batch: string) => void;
  onOffline: (batch: string) => void;
}

export function PatchCard({
  entry,
  isLatest,
  isAdmin,
  onDownload,
  onChangelog,
  onOffline,
}: PatchCardProps) {
  const meta = entry.meta;
  const downloadable = entry.mpqPath !== null;
  return (
    <article className="patch-card">
      <div className="patch-medal">
        <span className="medal-label">补丁</span>
        <span className="medal-number">#{meta.patch_number ?? "?"}</span>
      </div>
      <div className="patch-info">
        <div className="patch-name-row">
          {downloadable ? (
            <button
              type="button"
              className="patch-name"
              onClick={() => entry.mpqPath && onDownload(entry.mpqPath)}
            >
              {entry.mpqPath?.split("/").pop()}
            </button>
          ) : (
            <span className="patch-name">{meta.patch_file ?? meta.batch}</span>
          )}
          {isLatest && <span className="badge-latest">最新</span>}
        </div>
        <MetaChips meta={meta} />
        {meta.md5 && (
          <div className="md5-row">
            <Md5Chip md5={meta.md5} />
          </div>
        )}
      </div>
      <div className="patch-actions">
        {downloadable && (
          <button
            type="button"
            className="btn-wow"
            onClick={() => entry.mpqPath && onDownload(entry.mpqPath)}
          >
            ⬇ 下载补丁
          </button>
        )}
        {meta.has_changelog && (
          <button type="button" className="btn-ghost-gold" onClick={() => onChangelog(meta.batch)}>
            📜 更新公告
          </button>
        )}
        {isAdmin && (
          <button
            type="button"
            className="btn-ghost-danger"
            title="下线该批次（玩家将无法再下载）"
            onClick={() => onOffline(meta.batch)}
          >
            下线
          </button>
        )}
      </div>
    </article>
  );
}
