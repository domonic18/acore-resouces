import { normalizeFloat } from "./detailHelpers";
import type { ModelPreview, Resource } from "@/shared/types";

export type PreviewVariations = [string | null, string | null, string | null];

/** 从资源级模型预览响应提取三个贴图替换槽；全空视为未配置。 */
export function previewVariations(
  preview: ModelPreview | undefined,
): PreviewVariations | undefined {
  const slots = preview?.texture_variations ?? [];
  const mapped: PreviewVariations = [slots[0] || null, slots[1] || null, slots[2] || null];
  return mapped.some(Boolean) ? mapped : undefined;
}

/** 表单实时变体优先，未填写时回落到后端解析出的贴图变体槽。 */
export function resolvePreviewVariations(
  live: PreviewVariations | null | undefined,
  preview: ModelPreview | undefined,
): PreviewVariations | undefined {
  if (live && live.some(Boolean)) return live;
  return previewVariations(preview);
}

/** 资源预览初始缩放：变装读 costume.scale，其余读 CreatureDisplayInfo.scale。 */
export function resourcePreviewScale(resource: Resource): number {
  const raw =
    resource.resource_type === "costume"
      ? resource.costume.scale
      : resource.dbc.creature_display_info.scale;
  return normalizeFloat(raw) ?? 1;
}

/** 编辑态实时缩放：变装取表单 costume_scale，其余取表单 CreatureDisplayInfo.scale。 */
export function livePreviewScale(
  resource: Resource,
  live: { costumeScale?: unknown; displayScale?: unknown },
): number {
  const raw = resource.resource_type === "costume" ? live.costumeScale : live.displayScale;
  return normalizeFloat(raw) ?? 1;
}
