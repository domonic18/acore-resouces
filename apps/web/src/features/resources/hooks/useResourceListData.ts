import { useQueries, useQuery } from "@tanstack/react-query";
import { fetchAllResources, getResourceCount } from "@/shared/resources";
import { ALL_RESOURCE_TYPES, type ResourceTypeFilter } from "@/shared/resourceTypes";
import { queryKeys } from "@/shared/queryKeys";
import type { ResourceType } from "@/shared/types";

export function useResourceListData(
  typeParam: ResourceTypeFilter,
  /** 允许发起计数查询的资源类型（无权限的类型不发请求，避免 403 噪音） */
  allowedTypes: readonly ResourceType[] = ALL_RESOURCE_TYPES,
) {
  const allowed = new Set(allowedTypes);
  const counts = useQueries({
    queries: ALL_RESOURCE_TYPES.map((key) => ({
      queryKey: queryKeys.resources.count(key),
      queryFn: () => getResourceCount(key),
      enabled: allowed.has(key),
    })),
  });

  const {
    data: allItems,
    isLoading,
    error,
  } = useQuery({
    queryKey: queryKeys.resources.list(typeParam),
    queryFn: () => fetchAllResources(typeParam),
  });

  const countMap: Record<ResourceTypeFilter, number> = {
    mount: 0,
    pet: 0,
    npc: 0,
    costume: 0,
    all: 0,
  };
  ALL_RESOURCE_TYPES.forEach((type, index) => {
    const value = allowed.has(type) ? (counts[index]?.data ?? 0) : 0;
    countMap[type] = value;
    countMap.all += value;
  });

  return { allItems, isLoading, error, countMap };
}
