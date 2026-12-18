import { ResourceThumb } from "@/components/ResourceThumb";
import { ResourceStatusBadge } from "@/components/badges/ResourceStatusBadge";
import { SpecialFeatureBadge } from "@/components/badges/SpecialFeatureBadge";
import {
  resourceCategory,
  resourceFeatures,
  resourceTier,
  resourceVehicle,
} from "@/shared/resource-types";
import type { Resource } from "@/shared/types";

interface ResourceSelectRowProps {
  resource: Resource;
  selected: boolean;
  onToggle: (id: number) => void;
}

/** 向导资源多选的网格单元格：缩略图 + 名称 + 状态徽标（徽标按类型区分） */
export function ResourceSelectRow({
  resource,
  selected,
  onToggle,
}: ResourceSelectRowProps) {
  const label = resource.name || resource.model_folder;
  const features = resourceFeatures(resource);
  const visibleFeatures = features.slice(0, 2);
  const restFeatures = features.length - visibleFeatures.length;
  const tier = resourceTier(resource);
  const category = resourceCategory(resource);

  return (
    <label className="flex cursor-pointer items-center gap-2 bg-bg-surface px-3 py-2 text-sm hover:bg-bg-hover">
      <input
        type="checkbox"
        checked={selected}
        onChange={() => onToggle(resource.id)}
        className="h-4 w-4 shrink-0 accent-blue-500"
      />
      <span className="shrink-0 font-mono text-xs text-text-tertiary">
        #{String(resource.id).padStart(4, "0")}
      </span>
      <ResourceThumb resource={resource} size={32} />
      <span className="min-w-0 flex-1">
        <span className="block truncate" title={label}>
          {label}
        </span>
        <span className="mt-0.5 flex flex-wrap items-center gap-1">
          <ResourceStatusBadge resource={resource} />
          {tier && (
            <span
              className="shrink-0 text-xs text-text-tertiary"
              title="星级/稀有度"
            >
              {tier}
            </span>
          )}
          {resourceVehicle(resource) && (
            <span
              className="badge badge-blue shrink-0"
              title="已配置载具：导出时将生成 Vehicle.dbc / npc_spellclick_spells 产物"
            >
              载具
            </span>
          )}
          {visibleFeatures.map((f) => (
            <SpecialFeatureBadge key={f} feature={f} />
          ))}
          {restFeatures > 0 && (
            <span className="badge badge-gray" title={features.slice(2).join("、")}>
              +{restFeatures}
            </span>
          )}
          <span className="shrink-0 text-xs text-text-tertiary">
            {category ?? ""}
          </span>
        </span>
      </span>
    </label>
  );
}
