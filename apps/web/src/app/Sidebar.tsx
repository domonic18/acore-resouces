import { useEffect, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { KeyRound, LogOut, X } from "lucide-react";
import { cn } from "@/shared/utils";
import { LogoIcon } from "@/shared/components/ui/LogoIcon";
import { SHORT_VERSION } from "@/shared/config/version";
import { useAuth, resourcePermsOf } from "@/features/auth/hooks/useAuth";
import { LOCAL_LOGIN_PATH } from "@/features/auth/lib/sso";
import { ChangePasswordDialog } from "@/features/auth/ChangePasswordDialog";
import { adminNavGroups, buildViewerNavGroups, isActive } from "@/app/sidebarNav";

interface SidebarProps {
  /** 移动端抽屉是否打开（桌面端常驻侧栏，忽略该值） */
  open: boolean;
  onClose: () => void;
}

interface SidebarContentProps {
  onOpenPassword: () => void;
  onSignOut: () => void;
  /** 仅移动端抽屉传入：渲染头部关闭按钮 */
  onClose?: () => void;
}

function SidebarContent({ onOpenPassword, onSignOut, onClose }: SidebarContentProps) {
  const { pathname, search } = useLocation();
  const { user, isAdmin, hasPerm } = useAuth();

  const roleLabel = isAdmin ? "管理员" : "普通账号";
  const initial = (user?.username ?? "?").slice(0, 1).toUpperCase();
  const groups = isAdmin ? adminNavGroups : buildViewerNavGroups(hasPerm, resourcePermsOf(user));

  return (
    <>
      <div className="flex h-16 items-center gap-3 border-b border-border px-5">
        <div className="flex h-9 w-9 items-center justify-center">
          <LogoIcon className="h-9 w-9" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <div className="truncate text-[15px] font-bold tracking-tight">探险者宝库</div>
            <span className="text-[10px] font-medium text-text-tertiary">{SHORT_VERSION}</span>
          </div>
          <div className="text-[10px] text-text-tertiary">资源典藏与补丁工坊</div>
        </div>
        {onClose && (
          <button
            type="button"
            className="btn btn-icon btn-sm btn-ghost shrink-0"
            onClick={onClose}
            aria-label="关闭导航菜单"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4">
        {groups.map((group, groupIndex) => (
          <div key={group.label} className={groupIndex > 0 ? "mt-4" : ""}>
            <div className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-wider text-text-tertiary">
              {group.label}
            </div>
            {group.items.map((item) => (
              <NavLink
                key={item.path}
                to={item.path}
                onClick={onClose}
                className={cn(
                  "mb-0.5 flex items-center gap-3 rounded-md px-3 py-2.5 text-[13px] font-medium text-text-secondary transition-all",
                  isActive(item.path, pathname, search)
                    ? "bg-accent-soft text-accent"
                    : "hover:bg-bg-hover hover:text-text-primary",
                )}
              >
                <item.icon className="h-[18px] w-[18px]" />
                {item.label}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>

      <div className="border-t border-border p-3">
        <div className="flex items-center gap-2.5 rounded-md border border-border bg-bg-surface p-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-orange-500 to-red-500 text-xs font-semibold text-white">
            {initial}
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-xs font-semibold">{user?.username ?? "未登录"}</div>
            <div className="text-[11px] text-text-tertiary">{roleLabel}</div>
          </div>
          <button
            type="button"
            className="flex h-9 w-9 items-center justify-center rounded-md text-text-tertiary transition-colors hover:bg-bg-hover hover:text-text-primary lg:h-7 lg:w-7"
            title="修改密码"
            onClick={onOpenPassword}
          >
            <KeyRound className="h-4 w-4" />
          </button>
          <button
            type="button"
            className="flex h-9 w-9 items-center justify-center rounded-md text-text-tertiary transition-colors hover:bg-bg-hover hover:text-text-primary lg:h-7 lg:w-7"
            title="退出登录"
            onClick={onSignOut}
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </>
  );
}

export function Sidebar({ open, onClose }: SidebarProps) {
  const navigate = useNavigate();
  const { signOut } = useAuth();
  const [passwordOpen, setPasswordOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
    };
  }, [open, onClose]);

  function handleSignOut() {
    signOut();
    navigate(LOCAL_LOGIN_PATH, { replace: true });
  }

  return (
    <>
      <aside className="fixed inset-y-0 left-0 z-50 hidden w-60 flex-col border-r border-border bg-bg-elevated lg:flex">
        <SidebarContent onOpenPassword={() => setPasswordOpen(true)} onSignOut={handleSignOut} />
      </aside>

      {open && (
        <div className="lg:hidden">
          <button
            type="button"
            className="drawer-backdrop fixed inset-0 z-50 bg-black/60"
            aria-label="关闭导航菜单"
            onClick={onClose}
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label="主导航"
            className="drawer-panel fixed inset-y-0 left-0 z-50 flex w-60 max-w-[80vw] flex-col border-r border-border bg-bg-elevated shadow-xl"
          >
            <SidebarContent
              onOpenPassword={() => setPasswordOpen(true)}
              onSignOut={handleSignOut}
              onClose={onClose}
            />
          </div>
        </div>
      )}

      <ChangePasswordDialog open={passwordOpen} onClose={() => setPasswordOpen(false)} />
    </>
  );
}
