import { useEffect, useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { Globe, LogIn, ShieldCheck } from "lucide-react";
import { useAuth } from "@/features/auth/hooks/useAuth";
import { useSsoEnabled } from "@/features/auth/hooks/useSsoEnabled";
import {
  LOCAL_LOGIN_PATH,
  isLocalLoginForced,
  postLoginPath,
  ssoErrorText,
  ssoLoginUrl,
} from "@/features/auth/lib/sso";
import { login } from "@/shared/auth";

const BRAND_HEADER = (
  <div className="mb-6 flex flex-col items-center gap-2">
    <div className="flex h-12 w-12 items-center justify-center rounded-lg border border-border bg-accent-soft">
      <ShieldCheck className="h-6 w-6 text-accent" />
    </div>
    <h1 className="display-title text-2xl">探险者宝库</h1>
    <div className="flex w-44 items-center gap-2">
      <span className="h-px flex-1 bg-[color:var(--gold-btn-border)]" />
      <i className="text-[10px] not-italic text-[color:var(--border-hover)]">◆</i>
      <span className="h-px flex-1 bg-[color:var(--gold-btn-border)]" />
    </div>
  </div>
);

export function LoginPage() {
  const { signIn, justSignedOut } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const from = postLoginPath((location.state as { from?: string } | null)?.from);
  const { isLoading: ssoLoading, enabled: ssoEnabled } = useSsoEnabled();
  const params = new URLSearchParams(location.search);
  const localForcedByUrl = isLocalLoginForced(location.search);
  const localForced = localForcedByUrl || justSignedOut;
  const ssoError = ssoErrorText(params.get("sso_error"));
  const autoRedirect = ssoEnabled && !localForced;

  useEffect(() => {
    if (autoRedirect) {
      window.location.assign(ssoLoginUrl(from));
    }
  }, [autoRedirect, from]);

  // 主动登出后把 ?local=1 固化进 URL：刷新页面也不会被 SSO 自动拉回同一账号
  if (justSignedOut && !localForcedByUrl) {
    return <Navigate to={LOCAL_LOGIN_PATH} replace />;
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const result = await login(username.trim(), password);
      signIn(
        {
          account_id: result.account_id,
          username: result.username,
          role: result.role,
          permissions: result.permissions,
        },
        result.token,
      );
      navigate(from, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "登录失败，请稍后重试");
    } finally {
      setSubmitting(false);
    }
  }

  if (ssoLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center px-4">
        <div className="w-full max-w-sm">
          {BRAND_HEADER}
          <div className="card p-6 text-center text-sm text-text-secondary">正在检查登录方式…</div>
        </div>
      </div>
    );
  }

  if (autoRedirect) {
    const target = ssoLoginUrl(from);
    return (
      <div className="flex min-h-screen items-center justify-center px-4">
        <div className="w-full max-w-sm">
          {BRAND_HEADER}
          <div className="card flex flex-col items-center gap-3 p-6 text-center">
            <Globe className="h-6 w-6 text-accent" />
            <div className="text-sm text-text-secondary">正在跳转到 lokta 主站登录…</div>
            <a className="text-xs text-accent underline" href={target}>
              如未自动跳转，请点击这里
            </a>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-sm">
        {BRAND_HEADER}
        <p className="mb-4 text-center text-sm text-text-secondary">
          {ssoEnabled
            ? "管理员本地应急登录（普通账号请使用 lokta 主站登录）"
            : "使用本地管理员账号登录"}
        </p>
        <form onSubmit={handleSubmit} className="card p-6">
          <div className="flex flex-col gap-4">
            <div className="flex flex-col gap-1.5">
              <label className="form-label" htmlFor="login-username">
                账号
              </label>
              <input
                id="login-username"
                className="form-input"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="管理员用户名"
                autoComplete="username"
                autoFocus
                required
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <label className="form-label" htmlFor="login-password">
                密码
              </label>
              <input
                id="login-password"
                className="form-input"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="登录密码"
                autoComplete="current-password"
                required
              />
            </div>
            {error || ssoError ? (
              <div className="rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-danger">
                {error || ssoError}
              </div>
            ) : null}
            <button
              type="submit"
              className="btn btn-primary w-full justify-center"
              disabled={submitting || !username.trim() || !password}
            >
              <LogIn className="h-4 w-4" />
              {submitting ? "登录中…" : "登录"}
            </button>
            {ssoEnabled ? (
              <a className="btn w-full justify-center" href={ssoLoginUrl(from)}>
                <Globe className="h-4 w-4" /> 使用 lokta 主站账号登录
              </a>
            ) : null}
          </div>
        </form>
        <p className="mt-4 text-center text-xs text-text-tertiary">
          {ssoEnabled
            ? "主站账号首次登录会自动创建本地账号；需管理员绑定用户组后才会获得查看权限；如需切换主站账号请先在 lokta.cn 退出登录"
            : "本地管理员账号为应急登录入口；配置 lokta 主站 SSO 后普通账号走主站登录"}
        </p>
      </div>
    </div>
  );
}
