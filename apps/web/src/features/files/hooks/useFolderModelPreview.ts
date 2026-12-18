import { useQuery } from "@tanstack/react-query";
import { getModelPreview } from "@/shared/resources";
import { queryKeys } from "@/shared/queryKeys";

/** 文件目录页选中 .m2 后的模型预览（按解析出的模型目录缓存） */
export function useFolderModelPreview(
  modelFolder: string | undefined,
  resourceType: string | undefined,
  enabled: boolean,
) {
  return useQuery({
    queryKey: queryKeys.files.folderModelPreview(modelFolder, resourceType),
    queryFn: () => getModelPreview(modelFolder as string, resourceType),
    enabled: enabled && !!modelFolder,
  });
}
