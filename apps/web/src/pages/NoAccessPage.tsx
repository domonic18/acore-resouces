import { KeyRound } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "@/features/auth/hooks/useAuth";
import { LOCAL_LOGIN_PATH } from "@/features/auth/lib/sso";

/** 无任何查看权限的账号落脚页：提示联系管理员，并提供退出切换账号入口。 */
export function NoAccessPage() {
  const navigate = useNavigate();
  const { user, signOut } = useAuth();

  function handleSignOut() {
    signOut();
    navigate(LOCAL_LOGIN_PATH, { replace: true });
  }

  return (
    <div className="flex h-full items-center justify-center p-8">
      <div className="empty-state">
        <KeyRound className="h-10 w-10 text-text-tertiary" />
        <h3>当前账号没有任何访问权限</h3>
        <p>请联系管理员在「账号权限」页为该账号分配查看权限。</p>
        {user ? <p className="mt-2">当前账号：{user.username}</p> : null}
        <button type="button" className="btn btn-sm mt-4" onClick={handleSignOut}>
          退出并切换账号
        </button>
      </div>
    </div>
  );
}
