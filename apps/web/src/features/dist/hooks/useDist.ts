import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteDistBatch, getDistChangelog, getDistTree } from "@/shared/dist";
import { STALE_TIME } from "@/shared/queryClient";
import { queryKeys } from "@/shared/queryKeys";

/** 玩家下载树（发布即上架，无轮询需求） */
export function useDistTree() {
  return useQuery({
    queryKey: queryKeys.dist.tree(),
    queryFn: getDistTree,
    staleTime: STALE_TIME.dist,
  });
}

/** 批次玩家公告（Markdown） */
export function useDistChangelog(batch: string | null) {
  return useQuery({
    queryKey: queryKeys.dist.changelog(batch),
    queryFn: () => getDistChangelog(batch as string),
    enabled: !!batch,
    retry: false,
  });
}

/** admin：下线批次（删除 dist 下整个批次目录） */
export function useDistBatchDelete() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (batch: string) => deleteDistBatch(batch),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.dist.tree() });
      queryClient.invalidateQueries({ queryKey: queryKeys.dist.adminBatches() });
    },
  });
}
