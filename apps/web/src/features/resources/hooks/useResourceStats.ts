import { useQueries } from "@tanstack/react-query";
import { listResources } from "@/shared/resources";
import { queryKeys } from "@/shared/queryKeys";

export function useResourceStats() {
  const results = useQueries({
    queries: [
      {
        queryKey: queryKeys.resources.stats("mount"),
        queryFn: () => listResources("mount", { page_size: 1 }),
      },
      {
        queryKey: queryKeys.resources.stats("pet"),
        queryFn: () => listResources("pet", { page_size: 1 }),
      },
      {
        queryKey: queryKeys.resources.stats("npc"),
        queryFn: () => listResources("npc", { page_size: 1 }),
      },
      {
        queryKey: queryKeys.resources.statsPending("mount"),
        queryFn: () => listResources("mount", { page_size: 1, debug_status: "pending" }),
      },
      {
        queryKey: queryKeys.resources.statsPending("pet"),
        queryFn: () => listResources("pet", { page_size: 1, debug_status: "pending" }),
      },
      {
        queryKey: queryKeys.resources.statsPending("npc"),
        queryFn: () => listResources("npc", { page_size: 1, debug_status: "pending" }),
      },
    ],
  });

  const [mountRes, petRes, npcRes, mountPending, petPending, npcPending] = results;
  return {
    isLoading: results.some((r) => r.isLoading),
    data: {
      mount: mountRes.data?.total ?? 0,
      pet: petRes.data?.total ?? 0,
      npc: npcRes.data?.total ?? 0,
      pending:
        (mountPending.data?.total ?? 0) +
        (petPending.data?.total ?? 0) +
        (npcPending.data?.total ?? 0),
    },
  };
}
