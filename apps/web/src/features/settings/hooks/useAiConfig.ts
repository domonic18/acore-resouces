import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getAiConfig, testAiConfig, updateAiConfig } from "@/shared/settings";
import { STALE_TIME } from "@/shared/queryClient";
import { queryKeys } from "@/shared/queryKeys";
import type { AiConfigUpdateRequest } from "@/shared/types";

export function useAiConfig() {
  return useQuery({
    queryKey: queryKeys.settings.aiConfig(),
    queryFn: getAiConfig,
    staleTime: STALE_TIME.default,
  });
}

export function useUpdateAiConfig() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AiConfigUpdateRequest) => updateAiConfig(body),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.settings.aiConfig(), data);
    },
  });
}

export function useTestAiConfig() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => testAiConfig(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.settings.aiConfig() });
    },
  });
}
