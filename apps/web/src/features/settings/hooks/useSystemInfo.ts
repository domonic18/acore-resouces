import { useQuery } from "@tanstack/react-query";
import { getSystemInfo } from "@/shared/system";
import { queryKeys } from "@/shared/queryKeys";

export function useSystemInfo() {
  return useQuery({
    queryKey: queryKeys.system.info(),
    queryFn: getSystemInfo,
  });
}
