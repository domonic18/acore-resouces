/** SSO 前端纯函数：回调片段解析、next 白名单校验、错误文案与跳转地址。 */

import { API_BASE } from "@/shared/api";

const MAX_NEXT_LENGTH = 512;
const MIN_PRINTABLE_ORD = 32;

/** 强制显示本地管理员表单的登录页地址（主动登出后用，避免被 SSO 自动拉起循环）。 */
export const LOCAL_LOGIN_PATH = "/login?local=1";

/** 登录后回跳路径：无权限页不是有意义的目标，回退首页。 */
export function postLoginPath(from: string | null | undefined): string {
  const value = (from ?? "").trim();
  if (!value || value === "/no-access") return "/";
  return value;
}

export interface SsoCallbackParams {
  token: string;
  next: string;
}

/** 只接受站内相对路径（防开放重定向）；非法值回退 `/`，口径与后端 sanitize_next 一致。 */
export function safeNextPath(next: string | null | undefined): string {
  const value = (next ?? "").trim();
  if (!value || value.length > MAX_NEXT_LENGTH) return "/";
  if (!value.startsWith("/") || value.startsWith("//") || value.includes("\\")) return "/";
  for (const ch of value) {
    if (ch.charCodeAt(0) < MIN_PRINTABLE_ORD) return "/";
  }
  return value;
}

/** 解析回调页 URL 片段 `#token=...&next=...`；缺少 token 返回 null。 */
export function parseSsoCallbackHash(hash: string): SsoCallbackParams | null {
  const raw = hash.startsWith("#") ? hash.slice(1) : hash;
  if (!raw) return null;
  const params = new URLSearchParams(raw);
  const token = (params.get("token") ?? "").trim();
  if (!token) return null;
  return { token, next: safeNextPath(params.get("next")) };
}

/** 本地管理员表单是否被强制显示（`?local=1` 或 SSO 失败回跳 `?sso_error=`）。 */
export function isLocalLoginForced(search: string): boolean {
  const params = new URLSearchParams(search);
  return params.get("local") === "1" || params.has("sso_error");
}

const SSO_ERROR_MESSAGES: Record<string, string> = {
  state: "登录状态校验失败或已过期，请重新登录",
  code: "主站授权已失效，请重新登录",
  config: "SSO 登录尚未正确配置，请联系管理员",
};

/** SSO 回跳错误码 → 可读文案；无错误码返回空串。 */
export function ssoErrorText(code: string | null): string {
  if (!code) return "";
  return SSO_ERROR_MESSAGES[code] ?? "主站登录失败，请重新登录";
}

/** 跳转本系统 SSO 登录入口（后端 302 到 lokta 主站授权页）。 */
export function ssoLoginUrl(next: string): string {
  return `${API_BASE}/api/auth/sso/login?next=${encodeURIComponent(safeNextPath(next))}`;
}
