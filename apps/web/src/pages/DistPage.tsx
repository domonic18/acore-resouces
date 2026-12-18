import { useMemo, useState } from "react";
import { useAuth } from "@/features/auth/hooks/useAuth";
import { useDistTree } from "@/features/dist/hooks/useDist";
import { downloadDistFile } from "@/shared/dist";
import { LATEST_COUNT } from "@/features/dist/lib/constants";
import { collectBatches } from "@/features/dist/lib/batches";
import { TitleOrnament } from "@/features/dist/components/TitleOrnament";
import { PatchCard } from "@/features/dist/components/PatchCard";
import { HistoryRow } from "@/features/dist/components/HistoryRow";
import { ChangelogDialog } from "@/features/dist/components/ChangelogDialog";
import { OfflineDialog } from "@/features/dist/components/OfflineDialog";
import "@/features/dist/dist-wow.css";

export function DistPage() {
  const { isAdmin } = useAuth();
  const treeQuery = useDistTree();
  const [changelogBatch, setChangelogBatch] = useState<string | null>(null);
  const [offlineBatch, setOfflineBatch] = useState<string | null>(null);

  const batches = useMemo(() => collectBatches(treeQuery.data), [treeQuery.data]);
  const latest = batches.slice(0, LATEST_COUNT);
  const history = batches.slice(LATEST_COUNT);

  const handleDownload = (path: string) => {
    downloadDistFile(path);
  };

  const shared = {
    isAdmin,
    onDownload: handleDownload,
    onChangelog: setChangelogBatch,
    onOffline: setOfflineBatch,
  };

  return (
    <div className="dist-wow">
      <div className="dist-wow-inner">
        <h1 className="page-title">补丁下载</h1>
        <TitleOrnament />
        <p className="subtitle">
          下载最新的补丁文件放入游戏客户端 <b>Data</b> 目录；「更新公告」查看本批次的更新内容。
        </p>

        {treeQuery.isLoading && <p className="loading">正在召唤补丁列表...</p>}

        {treeQuery.isError && (
          <p className="error-box">
            补丁列表加载失败：
            {treeQuery.error instanceof Error ? treeQuery.error.message : "未知错误"}
          </p>
        )}

        {!treeQuery.isLoading && !treeQuery.isError && batches.length === 0 && (
          <div className="empty-state">
            <span className="empty-ornament">◆ ◇ ◆</span>
            <p>暂无补丁</p>
          </div>
        )}

        {!treeQuery.isLoading && !treeQuery.isError && batches.length > 0 && (
          <>
            <div className="patch-list">
              {latest.map((entry, index) => (
                <PatchCard
                  key={entry.meta.batch}
                  entry={entry}
                  isLatest={index === 0}
                  {...shared}
                />
              ))}
            </div>
            {history.length > 0 && (
              <details className="history-block">
                <summary>
                  📜 历史补丁
                  <span className="hist-count">{history.length} 个</span>
                </summary>
                <div className="history-list">
                  {history.map((entry) => (
                    <HistoryRow key={entry.meta.batch} entry={entry} {...shared} />
                  ))}
                </div>
              </details>
            )}
          </>
        )}

        <p className="footer-note">仅供内测使用</p>
      </div>

      {changelogBatch && (
        <ChangelogDialog batch={changelogBatch} onClose={() => setChangelogBatch(null)} />
      )}
      {offlineBatch && <OfflineDialog batch={offlineBatch} onClose={() => setOfflineBatch(null)} />}
    </div>
  );
}
