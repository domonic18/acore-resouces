import { Link } from "react-router-dom";
import { Eye, Package, Pencil, Sparkles } from "lucide-react";
import { useCanWrite } from "@/features/auth/hooks/useAuth";
import { useResourceListLinkState } from "@/features/resources/hooks/useResourceListLinkState";
import type { Resource } from "@/shared/types";

export function ResourceRowActions({ resource }: { resource: Resource }) {
  const canWrite = useCanWrite();
  const { listState, saveScrollAndNavigate } = useResourceListLinkState();
  return (
    <td className="whitespace-nowrap text-right">
      <div className="inline-flex items-center justify-end gap-1.5">
        <Link
          to={`/resources/${resource.resource_type}/${resource.id}`}
          state={listState}
          onClick={saveScrollAndNavigate}
          className="btn btn-icon btn-sm"
          title={canWrite ? "编辑资源" : "查看详情"}
          aria-label={canWrite ? "编辑资源" : "查看详情"}
        >
          <Pencil className="h-3.5 w-3.5" />
        </Link>
        {canWrite && (
          <Link
            to={`/preview/${resource.resource_type}/${resource.id}`}
            state={listState}
            onClick={saveScrollAndNavigate}
            className="btn btn-icon btn-sm btn-primary"
            title="预览模型"
            aria-label="预览模型"
          >
            <Eye className="h-3.5 w-3.5" />
          </Link>
        )}
        {resource.official_db.spell_wowhead_url && (
          <a
            href={resource.official_db.spell_wowhead_url}
            target="_blank"
            rel="noopener noreferrer"
            className="btn btn-icon btn-sm btn-ghost text-text-tertiary hover:text-accent"
            title="查看 Wowhead 法术页"
            aria-label="查看 Wowhead 法术页"
            onClick={(e) => e.stopPropagation()}
          >
            <Sparkles className="h-3.5 w-3.5" />
          </a>
        )}
        {resource.official_db.item_wowhead_url && (
          <a
            href={resource.official_db.item_wowhead_url}
            target="_blank"
            rel="noopener noreferrer"
            className="btn btn-icon btn-sm btn-ghost text-text-tertiary hover:text-accent"
            title="查看 Wowhead 物品页"
            aria-label="查看 Wowhead 物品页"
            onClick={(e) => e.stopPropagation()}
          >
            <Package className="h-3.5 w-3.5" />
          </a>
        )}
      </div>
    </td>
  );
}
