import { useQuery } from "@tanstack/react-query";
import { getPatchPreview, getResourceFlow, getResourceRelationships } from "@/shared/patches";
import { STALE_TIME } from "@/shared/queryClient";
import { queryKeys } from "@/shared/queryKeys";

/** 补丁预览（所见即所得），坐骑 / 变装通用 */
export function usePatchPreview(resourceType: string, resourceId: number | null, enabled = true) {
  return useQuery({
    queryKey: queryKeys.patches.preview(resourceType, resourceId),
    queryFn: () => getPatchPreview(resourceType, resourceId as number),
    enabled: enabled && resourceId !== null,
    staleTime: STALE_TIME.medium,
  });
}

/** 资源的跨数据源关联校验结果 */
export function useResourceRelationships(resourceType: string, resourceId: number | null) {
  return useQuery({
    queryKey: queryKeys.resources.relationships(resourceType, resourceId),
    queryFn: () => getResourceRelationships(resourceType, resourceId as number),
    enabled: resourceId !== null,
    staleTime: STALE_TIME.medium,
  });
}

/** 资源在生产流程中的位置与各步状态 */
export function useResourceFlow(resourceType: string, resourceId: number | null) {
  return useQuery({
    queryKey: queryKeys.resources.flow(resourceType, resourceId),
    queryFn: () => getResourceFlow(resourceType, resourceId as number),
    enabled: resourceId !== null,
  });
}
