import { ExternalLink } from "lucide-react";
import { useAuth } from "@/features/auth/hooks/useAuth";
import { getWowdbEntryUrl } from "@/shared/resources";

interface DropSourceLinkProps {
  source: "creature" | "gameobject";
  entry: number | null | undefined;
  /** 已格式化的掉落文案；无链接条件（未配置 wowdb 或无 entry）时原样输出纯文本 */
  label: string;
  className?: string;
}

/** 掉落来源 → acore-wowdb 页面（creature → /npc/，gameobject → /object/），新窗口打开。 */
export function DropSourceLink({ source, entry, label, className }: DropSourceLinkProps) {
  const { user } = useAuth();
  const url = getWowdbEntryUrl(user?.wowdb_base_url, source, entry);
  if (!url) return <span className={className}>{label}</span>;
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className={className}
      title={`${label} — 在 wowdb 中查看出处`}
    >
      {label}
      <ExternalLink className="ml-1 inline h-3 w-3" />
    </a>
  );
}
