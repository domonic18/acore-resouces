import { useQuery } from "@tanstack/react-query";
import { getModelPreview } from "@/shared/resources";
import { queryKeys } from "@/shared/queryKeys";

/** 模型预览元数据（按模型目录 + 资源类型缓存） */
export function useModelPreview(
  modelFolder: string | undefined,
  resourceType: string | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: queryKeys.resources.modelPreview(modelFolder, resourceType),
    queryFn: () => getModelPreview(modelFolder as string, resourceType),
    enabled: enabled && !!modelFolder,
  });
}
