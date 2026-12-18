import { useQuery } from "@tanstack/react-query";
import { getFileTreeChildren } from "@/shared/files";
import { queryKeys } from "@/shared/queryKeys";
import { STALE_TIME } from "@/shared/queryClient";

/** 目录树展开时按需拉取子节点（结果按目录路径缓存 5 分钟） */
export function useFileTreeChildren(root: "sources" | "resources", path: string, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.files.children(root, path),
    queryFn: () => getFileTreeChildren(root, path),
    enabled,
    staleTime: STALE_TIME.long,
  });
}
