import { Link } from "react-router-dom";
import { ResourceThumb } from "@/components/ResourceThumb";
import { useResourceListLinkState } from "@/features/resources/hooks/useResourceListLinkState";
import { CopyResourceButton } from "./CopyResourceButton";
import type { Resource } from "@/shared/types";

export function ResourceNameCell({ resource }: { resource: Resource }) {
  const { listState, saveScrollAndNavigate } = useResourceListLinkState();
  return (
    <div className="flex items-center gap-2">
      <Link
        to={`/resources/${resource.resource_type}/${resource.id}`}
        state={listState}
        onClick={saveScrollAndNavigate}
        className="name-cell min-w-0 flex-1"
        title={resource.name || resource.model_folder || ""}
      >
        <ResourceThumb resource={resource} />
        <div className="min-w-0">
          <div className="resource-name truncate">
            {resource.name || resource.model_folder || "—"}
          </div>
          <div className="resource-meta truncate">
            id: {String(resource.id).padStart(4, "0")} · {resource.model_folder ?? "—"}
          </div>
        </div>
      </Link>
      <CopyResourceButton resource={resource} />
    </div>
  );
}
