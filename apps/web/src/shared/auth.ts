import { apiFetch, apiGetJson } from "@/shared/api";
import { RESOURCE_TYPES, RESOURCE_TYPE_REGISTRY } from "@/shared/resourceTypes";
import { clearAccessToken, getAccessToken, setAccessToken } from "@/shared/token";

export interface AuthUser {
  account_id: number;
  username: string;
  role: "admin" | "viewer";
  /** viewer 的查看权限（dist/mount/pet/npc/costume/item）；admin 隐式全量，字段可能为空数组 */
  permissions: string[];
  /** acore-wowdb 站点根地址（/api/auth/me 与 /login 下发）；空 = 掉落来源不出跳转链接 */
  wowdb_base_url: string | null;
}

export interface LoginResponse extends AuthUser {
  token: string;
}

/** 可配置的查看权限（与后端 PERMISSION_CODES 对应，码表从资源注册表派生） */
export const PERMISSION_DEFS: { code: string; label: string }[] = [
  { code: "dist", label: "下载补丁" },
  ...RESOURCE_TYPES.map((type) => ({
    code: type,
    label: `${RESOURCE_TYPE_REGISTRY[type].label}查看`,
  })),
];

export interface LocalAccount {
  account_id: number;
  username: string;
  role: "admin" | "viewer";
  /** 生效查看权限（admin 全量 / 用户组预设 / 空） */
  permissions: string[];
  group_id: number | null;
  group_name: string | null;
  /** 主站账号有值（lokta 用户 id）；本地管理员账号为 null */
  portal_user_id: number | null;
  created_at: string;
  last_login_at: string | null;
}

export interface UserGroup {
  group_id: number;
  name: string;
  permissions: string[];
  member_count: number;
}

export interface GroupInput {
  name: string;
  permissions: string[];
}

export interface SsoStatus {
  enabled: boolean;
}

export interface AccountCreateInput {
  username: string;
  password: string;
}

export { clearAccessToken, getAccessToken, setAccessToken };

export async function login(username: string, password: string): Promise<LoginResponse> {
  const response = await apiFetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  return (await response.json()) as LoginResponse;
}

export async function fetchMe(): Promise<AuthUser> {
  return apiGetJson<AuthUser>("/api/auth/me");
}

/** 登出：后端吊销该账号全部令牌（含其他设备）。失败不阻断本地登出，由调用方清令牌。 */
export async function logout(): Promise<void> {
  await apiFetch("/api/auth/logout", { method: "POST" });
}

export async function listAccounts(search = "", limit = 50): Promise<LocalAccount[]> {
  const params = new URLSearchParams({ search, limit: String(limit) });
  return apiGetJson<LocalAccount[]>(`/api/auth/accounts?${params}`);
}

export async function createAccount(input: AccountCreateInput): Promise<LocalAccount> {
  const response = await apiFetch("/api/auth/accounts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  return (await response.json()) as LocalAccount;
}

export async function setAccountRole(
  accountId: number,
  role: "admin" | "viewer",
): Promise<LocalAccount> {
  const response = await apiFetch(`/api/auth/accounts/${accountId}/role`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role }),
  });
  return (await response.json()) as LocalAccount;
}

export async function setAccountGroup(
  accountId: number,
  groupId: number | null,
): Promise<LocalAccount> {
  const response = await apiFetch(`/api/auth/accounts/${accountId}/group`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ group_id: groupId }),
  });
  return (await response.json()) as LocalAccount;
}

export async function listGroups(): Promise<UserGroup[]> {
  return apiGetJson<UserGroup[]>("/api/auth/groups");
}

export async function createGroup(input: GroupInput): Promise<UserGroup> {
  const response = await apiFetch("/api/auth/groups", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  return (await response.json()) as UserGroup;
}

export async function updateGroup(groupId: number, input: GroupInput): Promise<UserGroup> {
  const response = await apiFetch(`/api/auth/groups/${groupId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  return (await response.json()) as UserGroup;
}

export async function deleteGroup(groupId: number): Promise<void> {
  await apiFetch(`/api/auth/groups/${groupId}`, { method: "DELETE" });
}

export async function fetchSsoStatus(): Promise<SsoStatus> {
  return apiGetJson<SsoStatus>("/api/auth/sso/status");
}

export async function resetAccountPassword(
  accountId: number,
  password: string,
): Promise<LocalAccount> {
  const response = await apiFetch(`/api/auth/accounts/${accountId}/password`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });
  return (await response.json()) as LocalAccount;
}

export async function deleteAccount(accountId: number): Promise<void> {
  await apiFetch(`/api/auth/accounts/${accountId}`, { method: "DELETE" });
}

export async function changeMyPassword(oldPassword: string, newPassword: string): Promise<void> {
  await apiFetch("/api/auth/me/password", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
  });
}
