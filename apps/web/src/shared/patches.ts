import { API_BASE, apiGetJson } from "@/shared/api";
import { getAccessToken } from "@/shared/token";
import type {
  MountPatchPreview,
  Paginated,
  PatchJob,
  ResourceFlowState,
  ResourceRelationshipReport,
} from "@/shared/types";

export function listPatchJobs(params: {
  status?: string;
  page?: number;
  page_size?: number;
}): Promise<Paginated<PatchJob>> {
  const query = new URLSearchParams();
  if (params.status) query.set("status", params.status);
  query.set("page", String(params.page ?? 1));
  query.set("page_size", String(params.page_size ?? 20));
  return apiGetJson<Paginated<PatchJob>>(`/api/patches?${query.toString()}`);
}

/** 产物文件的预览/下载链接（仅管理员；后端限定可下载目录并拒绝凭据/数据库文件） */
export function artifactUrl(relativePath: string): string {
  const token = getAccessToken();
  const suffix = token ? `?token=${encodeURIComponent(token)}` : "";
  return `${API_BASE}/api/files/artifact/${relativePath.replace(/^\/+/, "")}${suffix}`;
}

/* ---------- 生产流程只读端点 ---------- */

/** 坐骑补丁预览（所见即所得）：将要写入的 DBC/SQL 记录与全部问题清单 */
export function getPatchPreview(
  resourceType: string,
  resourceId: number,
): Promise<MountPatchPreview> {
  return apiGetJson<MountPatchPreview>(`/api/patches/preview/${resourceType}/${resourceId}`);
}

/** 资源的跨数据源关联校验结果 */
export function getResourceRelationships(
  resourceType: string,
  resourceId: number,
): Promise<ResourceRelationshipReport> {
  return apiGetJson<ResourceRelationshipReport>(
    `/api/resources/${resourceType}/${resourceId}/relationships`,
  );
}

/** 资源在生产流程中的位置与各步状态 */
export function getResourceFlow(
  resourceType: string,
  resourceId: number,
): Promise<ResourceFlowState> {
  return apiGetJson<ResourceFlowState>(`/api/resources/${resourceType}/${resourceId}/flow`);
}
