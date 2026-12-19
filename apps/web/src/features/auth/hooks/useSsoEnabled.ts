import { useQuery } from "@tanstack/react-query";
import { fetchSsoStatus } from "@/shared/auth";
import { queryKeys } from "@/shared/queryKeys";
import { STALE_TIME } from "@/shared/queryClient";

/** 探测 lokta 主站 SSO 是否启用；请求失败按未启用处理（回退本地登录表单）。 */
export function useSsoEnabled() {
  const query = useQuery({
    queryKey: queryKeys.auth.ssoStatus(),
    queryFn: fetchSsoStatus,
    staleTime: STALE_TIME.default,
    retry: false,
  });
  return {
    isLoading: query.isLoading,
    enabled: query.data?.enabled === true,
  };
}
