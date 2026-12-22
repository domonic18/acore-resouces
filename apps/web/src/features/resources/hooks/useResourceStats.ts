import { useQueries } from "@tanstack/react-query";
import { listResources } from "@/shared/resources";
import { MANAGED_RESOURCE_TYPES, type ManagedResourceType } from "@/shared/resourceTypes";
import { queryKeys } from "@/shared/queryKeys";

/** 仪表盘统计：每个资源管理类型的总数与待调试数（query 顺序 = [类型总数, 类型待调试] × 类型数） */
export function useResourceStats() {
  const results = useQueries({
    queries: MANAGED_RESOURCE_TYPES.flatMap((type) => [
      {
        queryKey: queryKeys.resources.stats(type),
        queryFn: () => listResources(type, { page_size: 1 }),
      },
      {
        queryKey: queryKeys.resources.statsPending(type),
        queryFn: () => listResources(type, { page_size: 1, debug_status: "pending" }),
      },
    ]),
  });

  const countAt = (index: number) => results[index]?.data?.total ?? 0;

  return {
    isLoading: results.some((r) => r.isLoading),
    totalOf: (type: ManagedResourceType) => countAt(2 * MANAGED_RESOURCE_TYPES.indexOf(type)),
    pending: MANAGED_RESOURCE_TYPES.reduce((sum, _, index) => sum + countAt(2 * index + 1), 0),
  };
}
