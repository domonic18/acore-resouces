import { useMemo } from "react";
import { useQueries } from "@tanstack/react-query";
import { listResources } from "@/shared/resources";
import { MANAGED_RESOURCE_TYPES } from "@/shared/resourceTypes";
import { queryKeys } from "@/shared/queryKeys";
import type { Resource } from "@/shared/types";

export function useRecentResources() {
  const results = useQueries({
    queries: MANAGED_RESOURCE_TYPES.map((type) => ({
      queryKey: queryKeys.resources.recent(type),
      queryFn: () =>
        listResources(type, {
          page_size: 5,
          sort_by: "updated_at",
          sort_order: "desc",
        }),
    })),
  });

  return useMemo(() => {
    const all: Resource[] = [];
    for (const res of results) {
      if (res.data) all.push(...res.data.items);
    }
    return all
      .sort((a, b) => new Date(b.updated_at ?? 0).getTime() - new Date(a.updated_at ?? 0).getTime())
      .slice(0, 5);
  }, [results]);
}
