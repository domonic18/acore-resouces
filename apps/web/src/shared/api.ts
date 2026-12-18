import type { ZodType } from "zod";
import { clearAccessToken, getAccessToken } from "@/shared/token";

export const API_BASE =
  import.meta.env.VITE_API_BASE_URL ??
  (import.meta.env.DEV ? "http://localhost:8000" : "");

export async function apiFetch(path: string, init?: RequestInit) {
  const url =
    path.startsWith("http://") || path.startsWith("https://")
      ? path
      : `${API_BASE}${path}`;
  const token = getAccessToken();
  const response = await fetch(url, {
    // 先展开 init 再覆盖 headers：调用方传入的 headers（如 Content-Type）
    // 必须与 Authorization 合并，而不是整体替换丢失鉴权头
    ...init,
    headers: {
      Accept: "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init?.headers || {}),
    },
  });

  if (!response.ok) {
    // 令牌失效/缺失：清掉本地状态并回登录页（登录请求本身除外，避免死循环）
    if (response.status === 401 && !path.startsWith("/api/auth/login")) {
      clearAccessToken();
      if (!window.location.pathname.startsWith("/login")) {
        window.location.assign("/login");
      }
    }
    const text = await response.text().catch(() => "");
    throw new Error(extractErrorMessage(text, response.status));
  }

  return response;
}

/** 从错误响应里取出可读文案：FastAPI 的 detail 优先，否则回退到原文。 */
function extractErrorMessage(text: string, status: number): string {
  try {
    const parsed: unknown = JSON.parse(text);
    if (
      parsed &&
      typeof parsed === "object" &&
      "detail" in parsed &&
      typeof (parsed as { detail: unknown }).detail === "string"
    ) {
      const detail = (parsed as { detail: string }).detail;
      if (detail.trim()) return detail;
    }
  } catch {
    // 非 JSON 响应（如 HTML 错误页），按原文处理
  }
  return text.trim() || `HTTP ${status}`;
}

export async function apiGetJson<T>(
  path: string,
  schema?: ZodType,
): Promise<T> {
  const response = await apiFetch(path);
  const data: unknown = await response.json();
  if (schema) {
    const result = schema.safeParse(data);
    if (!result.success) {
      const issue = result.error.issues[0];
      const where = issue
        ? `${issue.path.join(".") || "$"}：${issue.message}`
        : "结构不符";
      throw new Error(`接口响应校验失败（${path}）：${where}`);
    }
  }
  return data as T;
}
