import { useQuery } from "@tanstack/react-query";
import { getAllIcons } from "@/shared/resources";
import { queryKeys } from "@/shared/queryKeys";

export function useResourceIcons(enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.resources.icons(),
    queryFn: getAllIcons,
    enabled,
  });
}
