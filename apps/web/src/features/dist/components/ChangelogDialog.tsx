import { useEffect } from "react";
import ReactMarkdown from "react-markdown";
import { useDistChangelog } from "@/features/dist/hooks/useDist";
import { markdownComponents } from "@/shared/components/MarkdownRenderer";

export function ChangelogDialog({ batch, onClose }: { batch: string; onClose: () => void }) {
  const { data, isLoading, isError, error } = useDistChangelog(batch);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="changelog-layer" onClick={onClose}>
      <div
        className="changelog-dialog"
        role="dialog"
        aria-modal="true"
        onClick={(event) => event.stopPropagation()}
      >
        <button type="button" className="dialog-close" onClick={onClose} aria-label="关闭">
          ✕
        </button>
        <div className="dialog-title">更新公告 · 补丁批次 {batch}</div>
        <div className="dialog-ornament">
          <span />
          <i>◆</i>
          <span />
        </div>
        <div className="md-body">
          {isLoading && <p className="loading">加载中...</p>}
          {isError && (
            <p className="error-box">
              公告加载失败：
              {error instanceof Error ? error.message : "未知错误"}
            </p>
          )}
          {data && (
            <article>
              <ReactMarkdown components={markdownComponents}>{data.changelog}</ReactMarkdown>
            </article>
          )}
        </div>
      </div>
    </div>
  );
}
