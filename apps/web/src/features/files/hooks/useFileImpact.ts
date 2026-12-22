import { useQuery } from "@tanstack/react-query";
import { getFileImpact } from "@/shared/files";
import { queryKeys } from "@/shared/queryKeys";
import type { FileRoot } from "@/shared/files";

/** 删除 / 重命名前的影响（引用清单 + 两条规则的允许态）：每次打开都重新评估，不吃缓存 */
export function useFileImpact(root: FileRoot, path: string | null) {
  return useQuery({
    queryKey: queryKeys.files.impact(root, path),
    queryFn: () => {
      if (path === null) throw new Error("缺少目标路径");
      return getFileImpact(root, path);
    },
    enabled: path !== null,
    staleTime: 0,
  });
}
