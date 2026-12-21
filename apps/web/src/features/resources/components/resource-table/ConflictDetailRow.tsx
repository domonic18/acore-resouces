import { Link } from "react-router-dom";
import { X } from "lucide-react";
import { useResourceListLinkState } from "@/features/resources/hooks/useResourceListLinkState";
import type { Resource } from "@/shared/types";

interface ConflictDetailRowProps {
  resource: Resource;
  colSpan: number;
  onClose: () => void;
}

export function ConflictDetailRow({ resource, colSpan, onClose }: ConflictDetailRowProps) {
  const { listState, saveScrollAndNavigate } = useResourceListLinkState();
  const issues = resource.duplicate_issues ?? [];
  return (
    <tr key={`${resource.resource_type}-${resource.id}-conflicts`}>
      <td colSpan={colSpan} className="whitespace-normal">
        <div className="bg-danger/5 px-4 py-3">
          <div className="flex items-center justify-between">
            <h4 className="text-sm font-semibold text-danger">重复 ID 冲突详情</h4>
            <button
              type="button"
              onClick={onClose}
              className="btn btn-icon btn-xs btn-ghost text-text-tertiary hover:text-text-primary"
              title="收起"
              aria-label="收起"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <ul className="mt-2 space-y-2">
            {issues.map((issue, idx) => (
              <li key={idx} className="text-sm">
                <div className="font-medium text-text-primary">
                  {issue.field} = {issue.value}
                </div>
                <div className="text-text-secondary">
                  冲突资源：
                  {issue.resources.map((conflict, cidx) => (
                    <span key={conflict.id}>
                      {cidx > 0 && "、"}
                      <Link
                        to={`/resources/${conflict.resource_type}/${conflict.id}`}
                        state={listState}
                        onClick={saveScrollAndNavigate}
                        className="text-accent hover:underline"
                      >
                        {String(conflict.id).padStart(4, "0")}-
                        {conflict.name || conflict.model_folder || "—"}
                      </Link>
                    </span>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </div>
      </td>
    </tr>
  );
}
