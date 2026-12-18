import { API_BASE, apiFetch, apiGetJson } from "@/shared/api";
import { getAccessToken } from "@/shared/token";
import type {
  JobArtifactsOut,
  JobPlansOut,
  MountPatchPreview,
  Paginated,
  PatchJob,
  ResourceFlowState,
  ResourceRelationshipReport,
  ValidationReportOut,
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

/** 删除一个 MPQ 档案及其批次元数据 */
export function deleteMpqArchive(archive: string): Promise<{
  deleted: string;
  batch: string;
  source: string;
  size_bytes: number;
  reset_jobs: string[];
}> {
  return apiFetch(`/api/mpq/archives/${archive}`, {
    method: "DELETE",
  }).then(
    (res) =>
      res.json() as Promise<{
        deleted: string;
        batch: string;
        source: string;
        size_bytes: number;
        reset_jobs: string[];
      }>,
  );
}

/** 对一个构建侧 MPQ 档案执行 basic 混淆（dist 已上架档案会被后端拒绝） */
export function obfuscateMpqArchive(
  archive: string,
): Promise<{ rel_path: string; obfuscation: string; obfuscated_at: string }> {
  return apiFetch(`/api/mpq/archives/${archive}/obfuscate`, {
    method: "POST",
  }).then(
    (res) =>
      res.json() as Promise<{
        rel_path: string;
        obfuscation: string;
        obfuscated_at: string;
      }>,
  );
}

/* ---------- 生产流程只读端点 ---------- */

/** 坐骑补丁预览（所见即所得）：将要写入的 DBC/SQL 记录与全部问题清单 */
export function getPatchPreview(
  resourceType: string,
  resourceId: number,
): Promise<MountPatchPreview> {
  return apiGetJson<MountPatchPreview>(
    `/api/patches/preview/${resourceType}/${resourceId}`,
  );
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
  return apiGetJson<ResourceFlowState>(
    `/api/resources/${resourceType}/${resourceId}/flow`,
  );
}

/** 单个任务的校验报告切片 */
export function getJobValidationReport(
  jobId: string,
): Promise<ValidationReportOut> {
  return apiGetJson<ValidationReportOut>(
    `/api/patches/jobs/${jobId}/validation-report`,
  );
}

/** 批次的完整校验报告 */
export function getBatchValidationReport(
  batch: string,
): Promise<ValidationReportOut> {
  return apiGetJson<ValidationReportOut>(
    `/api/patches/reports/${batch}/validation-report`,
  );
}

/** 任务的 DBC/SQL 生成计划：stored 读 dry-run 落盘结果，live 现场重算 */
export function getJobPlans(
  jobId: string,
  source: "stored" | "live" = "stored",
): Promise<JobPlansOut> {
  return apiGetJson<JobPlansOut>(
    `/api/patches/jobs/${jobId}/plans?source=${source}`,
  );
}

/** 任务的产物清单（含可下载链接） */
export function getJobArtifacts(jobId: string): Promise<JobArtifactsOut> {
  return apiGetJson<JobArtifactsOut>(`/api/patches/jobs/${jobId}/artifacts`);
}
