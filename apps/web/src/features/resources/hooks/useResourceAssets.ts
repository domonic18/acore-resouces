import { useQuery } from "@tanstack/react-query";
import { getResourceAssets } from "@/shared/resources";
import { queryKeys } from "@/shared/queryKeys";

export function useResourceAssets(resourceType: string, resourceId: number, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.resources.assets(resourceType, resourceId),
    queryFn: () => getResourceAssets(resourceType, resourceId),
    enabled,
  });
}
