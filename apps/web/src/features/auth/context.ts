import { createContext } from "react";
import type { AuthUser } from "@/shared/auth";

export interface AuthContextValue {
  user: AuthUser | null;
  bootstrapping: boolean;
  isAdmin: boolean;
  /** 是否拥有某查看权限（admin 恒 true；未登录恒 false） */
  hasPerm: (code: string) => boolean;
  signIn: (user: AuthUser, token: string) => void;
  /** remote=false 只清本地状态（后端已吊销令牌的场景，如改密后），跳过登出请求 */
  signOut: (options?: { remote?: boolean }) => void;
  /** 是否刚执行过主动登出（登录页据此不自动跳回主站 SSO，避免登出死循环） */
  justSignedOut: boolean;
}

export const AuthContext = createContext<AuthContextValue | null>(null);
