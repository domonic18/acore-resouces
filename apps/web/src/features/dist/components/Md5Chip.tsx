import { useClipboard } from "@/shared/hooks/useClipboard";

export function Md5Chip({ md5, compact = false }: { md5: string; compact?: boolean }) {
  const { copied, copy } = useClipboard();
  return (
    <button
      type="button"
      className={`md5-chip${copied ? " copied" : ""}${compact ? " md5-chip-compact" : ""}`}
      title={compact ? `MD5 ${md5}（点击复制）` : "点击复制 MD5"}
      onClick={() => copy(md5)}
    >
      {!compact && <span className="md5-label">🔑 MD5</span>}
      <code>{compact ? `${md5.slice(0, 8)}…` : md5}</code>
    </button>
  );
}
