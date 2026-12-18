import { useQuery } from "@tanstack/react-query";
import { getFileTree } from "@/shared/files";
import { queryKeys } from "@/shared/queryKeys";

export function useFileTree(root: "sources" | "resources", depth: number) {
  return useQuery({
    queryKey: queryKeys.files.tree(root, depth),
    queryFn: () => getFileTree(root, depth),
  });
}
