import { useQuery } from "@tanstack/react-query";
import { getResourcePreview } from "@/shared/resources";
import { queryKeys } from "@/shared/queryKeys";

/** 资源级模型预览：按资源解析模型目录与形态（含变装原生 display）后返回 M2 元数据 */
export function useResourcePreview(resourceType: string, resourceId: number, enabled = true) {
  return useQuery({
    queryKey: queryKeys.resources.resourcePreview(resourceType, resourceId),
    queryFn: () => getResourcePreview(resourceType, resourceId),
    enabled: enabled && resourceId > 0,
  });
}
