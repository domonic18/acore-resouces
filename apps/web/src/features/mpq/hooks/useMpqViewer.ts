import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  fetchMpqArchives,
  fetchMpqChangelog,
  fetchMpqDbcRecord,
  fetchMpqDbcRecords,
  fetchMpqFile,
  fetchMpqFiles,
  type MpqRecordQuery,
} from "@/shared/mpq";
import { STALE_TIME } from "@/shared/queryClient";
import { queryKeys } from "@/shared/queryKeys";

export function useMpqArchives() {
  return useQuery({
    queryKey: queryKeys.mpq.archives(),
    queryFn: fetchMpqArchives,
    staleTime: STALE_TIME.long,
  });
}

export function useMpqFiles(archive: string | null, params: { prefix?: string; search?: string }) {
  return useQuery({
    queryKey: queryKeys.mpq.files(archive, params),
    queryFn: () => fetchMpqFiles(archive as string, params),
    enabled: !!archive,
    retry: false,
    staleTime: STALE_TIME.default,
  });
}

export function useMpqFile(archive: string | null, path: string | null) {
  return useQuery({
    queryKey: queryKeys.mpq.file(archive, path),
    queryFn: () => fetchMpqFile(archive as string, path as string),
    enabled: !!archive && !!path,
    retry: false,
    staleTime: STALE_TIME.default,
  });
}

export function useMpqDbcRecords(
  archive: string | null,
  path: string | null,
  params: MpqRecordQuery,
) {
  return useQuery({
    queryKey: queryKeys.mpq.dbcRecords(archive, path, params),
    queryFn: () => fetchMpqDbcRecords(archive as string, path as string, params),
    enabled: !!archive && !!path,
    placeholderData: keepPreviousData,
    retry: false,
    staleTime: STALE_TIME.default,
  });
}

export function useMpqDbcRecord(
  archive: string | null,
  path: string | null,
  recordId: number | null,
) {
  return useQuery({
    queryKey: queryKeys.mpq.dbcRecord(archive, path, recordId),
    queryFn: () => fetchMpqDbcRecord(archive as string, path as string, recordId as number),
    enabled: !!archive && !!path && recordId !== null,
    retry: false,
    staleTime: STALE_TIME.default,
  });
}

export function useMpqChangelog(archive: string | null) {
  return useQuery({
    queryKey: queryKeys.mpq.changelog(archive),
    queryFn: () => fetchMpqChangelog(archive as string),
    enabled: !!archive,
    retry: false,
    staleTime: STALE_TIME.default,
  });
}
