import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ShieldCheck } from "lucide-react";
import { useAuth } from "@/features/auth/hooks/useAuth";
import { parseSsoCallbackHash, LOCAL_LOGIN_PATH } from "@/features/auth/lib/sso";
import { fetchMe } from "@/shared/auth";
import { clearAccessToken, setAccessToken } from "@/shared/token";

/** lokta 主站 SSO 成功回跳页：从 URL 片段取本地 JWT → 确认身份 → 进站。 */
export function SsoCallbackPage() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [error, setError] = useState("");
  const startedRef = useRef(false);

  useEffect(() => {
    if (startedRef.current) return;
    startedRef.current = true;
    const parsed = parseSsoCallbackHash(location.hash);
    if (!parsed) {
      setError("登录回调参数无效，请重新登录");
      return;
    }
    setAccessToken(parsed.token);
    fetchMe()
      .then((user) => {
        signIn(user, parsed.token);
        navigate(parsed.next, { replace: true });
      })
      .catch((err: unknown) => {
        clearAccessToken();
        setError(err instanceof Error ? err.message : "登录失败，请重新登录");
      });
  }, [location.hash, navigate, signIn]);

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex flex-col items-center gap-2">
          <div className="flex h-12 w-12 items-center justify-center rounded-lg border border-border bg-accent-soft">
            <ShieldCheck className="h-6 w-6 text-accent" />
          </div>
          <h1 className="display-title text-2xl">探险者宝库</h1>
        </div>
        <div className="card flex flex-col items-center gap-3 p-6 text-center">
          {error ? (
            <>
              <div className="w-full rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-danger">
                {error}
              </div>
              <Link to={LOCAL_LOGIN_PATH} className="btn btn-primary w-full justify-center">
                返回登录
              </Link>
            </>
          ) : (
            <div className="text-sm text-text-secondary">正在完成 lokta 主站登录…</div>
          )}
        </div>
      </div>
    </div>
  );
}
