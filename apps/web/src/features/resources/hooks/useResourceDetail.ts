import { useQuery } from "@tanstack/react-query";
import { getResource } from "@/shared/resources";
import { queryKeys } from "@/shared/queryKeys";

export function useResourceDetail(resourceType: string, resourceId: number, enabled = true) {
  return useQuery({
    queryKey: queryKeys.resources.detail(resourceType, resourceId),
    queryFn: () => getResource(resourceType, resourceId),
    enabled,
  });
}
