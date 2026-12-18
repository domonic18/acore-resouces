import { useMutation, useQueryClient } from "@tanstack/react-query";
import { deleteMpqArchive } from "@/shared/mpq";
import { queryKeys } from "@/shared/queryKeys";

/** 删除一个 MPQ 档案（及其批次元数据） */
export function useDeleteMpqArchive() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (archive: string) => deleteMpqArchive(archive),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.mpq.archives() });
      queryClient.invalidateQueries({ queryKey: queryKeys.patches.batches() });
      queryClient.invalidateQueries({ queryKey: queryKeys.patches.jobs() });
    },
  });
}
