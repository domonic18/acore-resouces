import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { fetchDbcFiles, fetchDbcRecord, fetchDbcRecords, type DbcRecordQuery } from "@/shared/dbc";
import { STALE_TIME } from "@/shared/queryClient";
import { queryKeys } from "@/shared/queryKeys";

export function useDbcFiles() {
  return useQuery({
    queryKey: queryKeys.dbc.files(),
    queryFn: fetchDbcFiles,
    staleTime: STALE_TIME.long,
  });
}

export function useDbcRecords(file: string | null, params: DbcRecordQuery) {
  return useQuery({
    queryKey: queryKeys.dbc.records(file, params),
    queryFn: () => fetchDbcRecords(file as string, params),
    enabled: !!file,
    placeholderData: keepPreviousData,
    staleTime: STALE_TIME.default,
    retry: false,
  });
}

export function useDbcRecord(file: string | null, recordId: number | null) {
  return useQuery({
    queryKey: queryKeys.dbc.record(file, recordId),
    queryFn: () => fetchDbcRecord(file as string, recordId as number),
    enabled: !!file && recordId !== null,
    retry: false,
    staleTime: STALE_TIME.default,
  });
}
