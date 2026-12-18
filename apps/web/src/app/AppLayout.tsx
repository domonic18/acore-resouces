import { useCallback, useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { Eye, Menu } from "lucide-react";
import { TooltipProvider } from "@radix-ui/react-tooltip";
import { Sidebar } from "@/app/Sidebar";
import { LogoIcon } from "@/shared/components/ui/LogoIcon";
import { useAuth } from "@/features/auth/hooks/useAuth";

const DESKTOP_QUERY = "(min-width: 1024px)";

export function AppLayout() {
  const { isAdmin } = useAuth();
  const { pathname } = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const closeMenu = useCallback(() => setMenuOpen(false), []);

  useEffect(() => {
    closeMenu();
  }, [pathname, closeMenu]);

  useEffect(() => {
    const media = window.matchMedia(DESKTOP_QUERY);
    const onChange = (event: MediaQueryListEvent) => {
      if (event.matches) closeMenu();
    };
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, [closeMenu]);

  return (
    <TooltipProvider delayDuration={200}>
      <div className="flex min-h-screen">
        <Sidebar open={menuOpen} onClose={closeMenu} />
        <main className="flex min-w-0 flex-1 flex-col lg:ml-60">
          <header className="sticky top-0 z-40 flex h-12 items-center gap-2 border-b border-border bg-bg-elevated px-3 lg:hidden">
            <button
              type="button"
              className="btn btn-icon btn-sm btn-ghost"
              aria-label="打开导航菜单"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen(true)}
            >
              <Menu className="h-[18px] w-[18px]" />
            </button>
            <div className="flex min-w-0 items-center gap-2">
              <LogoIcon className="h-6 w-6 shrink-0" />
              <span className="truncate text-[15px] font-bold tracking-tight">探险者宝库</span>
            </div>
          </header>
          {!isAdmin && (
            <div className="viewer-banner">
              <Eye className="h-3.5 w-3.5 shrink-0" />
              查看模式：当前账号仅有查看权限，编辑功能仅限管理员
            </div>
          )}
          <div className="flex-1">
            <Outlet />
          </div>
        </main>
      </div>
    </TooltipProvider>
  );
}
