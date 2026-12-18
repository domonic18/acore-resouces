import { useCallback, useState } from "react";

export const COPY_FEEDBACK_MS = 1500;

/**
 * 剪贴板复制 + 短暂「已复制」状态。
 * 非安全上下文（无 navigator.clipboard）时静默失败。
 */
export function useClipboard(timeoutMs = COPY_FEEDBACK_MS) {
  const [copied, setCopied] = useState(false);
  const copy = useCallback(
    (value: string) => {
      navigator.clipboard
        .writeText(value)
        .then(() => {
          setCopied(true);
          window.setTimeout(() => setCopied(false), timeoutMs);
        })
        .catch(() => {
          // 剪贴板不可用时静默失败
        });
    },
    [timeoutMs],
  );
  return { copied, copy };
}
