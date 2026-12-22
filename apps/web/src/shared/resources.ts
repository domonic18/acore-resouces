import { API_BASE, apiFetch, apiGetJson } from "@/shared/api";
import { getAccessToken } from "@/shared/token";
import { MANAGED_RESOURCE_TYPES } from "@/shared/resourceTypes";
import { paginatedResourcesSchema, resourceSchema } from "@/shared/resourceSchema";
import type {
  AddedStatus,
  CompositeTextureLayer,
  DebugStatus,
  ItemDisplayInfoEntry,
  ItemDisplayInfoPage,
  PaginatedResources,
  Resource,
  ResourceAssets,
  ResourceType,
  ResourceUpdate,
  ModelPreview,
} from "@/shared/types";

/**
 * 预览图 URL 收口点。资源页用纯 <img src> 加载，带不了 Authorization 头，
 * 统一追加 ?token= 让中间件兜底鉴权（Header 请求优先，带头的调用不受影响）。
 */
function buildPreviewUrl(path: string): string {
  const token = getAccessToken();
  const suffix = token ? `${path.includes("?") ? "&" : "?"}token=${encodeURIComponent(token)}` : "";
  return `${API_BASE}${path}${suffix}`;
}

export function listResources(
  resourceType: string,
  params: {
    search?: string;
    added_status?: AddedStatus;
    debug_status?: DebugStatus;
    page?: number;
    page_size?: number;
    sort_by?: string;
    sort_order?: "asc" | "desc";
  },
): Promise<PaginatedResources> {
  const query = new URLSearchParams();
  if (params.search) query.set("search", params.search);
  if (params.added_status !== undefined) query.set("added_status", params.added_status);
  if (params.debug_status !== undefined) query.set("debug_status", params.debug_status);
  if (params.page) query.set("page", String(params.page));
  if (params.page_size) query.set("page_size", String(params.page_size));
  if (params.sort_by) query.set("sort_by", params.sort_by);
  if (params.sort_order) query.set("sort_order", params.sort_order);
  return apiGetJson<PaginatedResources>(
    `/api/resources/${resourceType}?${query.toString()}`,
    paginatedResourcesSchema,
  );
}

export function getResource(resourceType: string, id: number): Promise<Resource> {
  return apiGetJson<Resource>(`/api/resources/${resourceType}/${id}`, resourceSchema);
}

export function getResourceAssets(resourceType: string, id: number): Promise<ResourceAssets> {
  return apiGetJson(`/api/resources/${resourceType}/${id}/assets`);
}

export function getModelPreview(modelFolder: string, resourceType?: string): Promise<ModelPreview> {
  const query = new URLSearchParams();
  if (resourceType) query.set("resource_type", resourceType);
  return apiGetJson(`/api/preview/model/${encodeURIComponent(modelFolder)}?${query.toString()}`);
}

export function getResourcePreview(resourceType: string, id: number): Promise<ModelPreview> {
  return apiGetJson(`/api/preview/resource/${encodeURIComponent(resourceType)}/${id}`);
}

export function getBlpPreviewUrl(path: string, size?: number, lossless = false): string {
  const encoded = encodeURIComponent(path);
  const query = new URLSearchParams();
  if (size) query.set("size", String(size));
  if (lossless) query.set("lossless", "true");
  const search = query.toString();
  return buildPreviewUrl(`/api/preview/blp/${encoded}${search ? `?${search}` : ""}`);
}

/** 玩家种族模型贴图类型槽的合成图（配方来自 ModelPreview.texture_slots）。 */
export function getBlpCompositeUrl(
  width: number,
  height: number,
  layers: readonly CompositeTextureLayer[],
): string {
  const query = new URLSearchParams({ w: String(width), h: String(height) });
  layers.forEach((layer) => {
    query.append("layer", `${layer.path}@${layer.x},${layer.y},${layer.width},${layer.height}`);
  });
  return buildPreviewUrl(`/api/preview/composite?${query.toString()}`);
}

export function getIconPreviewUrl(iconName: string, size?: number): string {
  if (size) {
    return buildPreviewUrl(`/api/preview/icon/${encodeURIComponent(iconName)}?size=${size}`);
  }
  return buildPreviewUrl(`/api/preview/icon/${encodeURIComponent(iconName)}`);
}

export function getIconWowheadUrl(iconName: string): string {
  return `https://wow.zamimg.com/images/wow/icons/medium/${encodeURIComponent(iconName)}.jpg`;
}

/** 掉落来源的 acore-wowdb 页面地址：creature → /npc/{entry}，gameobject → /object/{entry}。 */
export function getWowdbEntryUrl(
  baseUrl: string | null | undefined,
  source: "creature" | "gameobject",
  entry: number | null | undefined,
): string | null {
  if (!baseUrl || !entry || entry <= 0) return null;
  return `${baseUrl}/${source === "gameobject" ? "object" : "npc"}/${entry}`;
}

export function getFilePreviewUrl(path: string): string {
  return buildPreviewUrl(`/api/preview/file/${encodeURIComponent(path)}`);
}

export function getM2FileUrl(relativePath: string): string {
  return getFilePreviewUrl(relativePath);
}

export async function fetchM2Binary(relativePath: string): Promise<ArrayBuffer> {
  const response = await apiFetch(getM2FileUrl(relativePath));
  return response.arrayBuffer();
}

export async function fetchAnimBinary(relativePath: string): Promise<ArrayBuffer> {
  const response = await apiFetch(getM2FileUrl(relativePath));
  return response.arrayBuffer();
}

export function getResourceCount(resourceType: string): Promise<number> {
  return listResources(resourceType, { page_size: 1 }).then((res) => res.total);
}

export async function fetchAllResources(
  resourceType: ResourceType | "all",
  opts?: { addedOnly?: boolean },
): Promise<Resource[]> {
  const types = resourceType === "all" ? MANAGED_RESOURCE_TYPES : [resourceType];
  const all: Resource[] = [];
  await Promise.all(
    types.map(async (type) => {
      const items: Resource[] = [];
      let page = 1;
      let hasMore = true;
      while (hasMore) {
        const res = await listResources(type, {
          page,
          page_size: 100,
        });
        items.push(...res.items);
        if (res.items.length < res.page_size || page >= 100) {
          hasMore = false;
        } else {
          page += 1;
        }
      }
      all.push(...items);
    }),
  );
  const filtered = opts?.addedOnly ? all.filter((r) => r.added_status !== "not_added") : all;
  return filtered.sort((a, b) => b.id - a.id);
}

export async function getAllIcons(): Promise<string[]> {
  return apiGetJson("/api/preview/icons");
}

export async function searchItemDisplayInfo(params: {
  search?: string;
  limit?: number;
  offset?: number;
}): Promise<ItemDisplayInfoPage> {
  const query = new URLSearchParams();
  if (params.search) query.set("search", params.search);
  if (params.limit) query.set("limit", String(params.limit));
  if (params.offset) query.set("offset", String(params.offset));
  return apiGetJson(`/api/dbc/item-display-info?${query.toString()}`);
}

export async function getItemDisplayInfo(id: number): Promise<ItemDisplayInfoEntry> {
  return apiGetJson(`/api/dbc/item-display-info/${id}`);
}

export async function updateResourceIcon(
  resourceType: string,
  id: number,
  iconName: string,
): Promise<Resource> {
  return apiFetch(`/api/resources/${resourceType}/${id}/icon`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ icon_name: iconName }),
  }).then((res) => res.json() as Promise<Resource>);
}

export async function updateResource(
  resourceType: string,
  id: number,
  update: ResourceUpdate,
): Promise<Resource> {
  return apiFetch(`/api/resources/${resourceType}/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(update),
  }).then((res) => res.json() as Promise<Resource>);
}
