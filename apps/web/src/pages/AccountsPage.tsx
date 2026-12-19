import { Plus, Search, ShieldCheck, UserCog } from "lucide-react";
import { useAccountsPage } from "@/features/accounts/hooks/useAccountsPage";
import { AccountTable } from "@/features/accounts/components/AccountTable";
import { CreateAccountDialog } from "@/features/accounts/components/CreateAccountDialog";
import { GroupDialog } from "@/features/accounts/components/GroupDialog";
import { GroupsCard } from "@/features/accounts/components/GroupsCard";
import { ResetPasswordDialog } from "@/features/accounts/components/ResetPasswordDialog";

export function AccountsPage() {
  const state = useAccountsPage();
  const { user, isAdmin, search, setSearch, setCreateOpen } = state;

  return (
    <div className="content">
      <header className="topbar">
        <h1 className="page-title">账号权限</h1>
        <div className="topbar-actions">
          <div className="relative w-full sm:w-auto">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-text-tertiary" />
            <input
              className="form-input w-full pl-8 text-xs sm:w-56"
              placeholder="搜索账号…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => setCreateOpen(true)}
          >
            <Plus className="h-4 w-4" /> 新建账号
          </button>
        </div>
      </header>

      {!isAdmin ? (
        <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
          仅管理员可管理账号。当前角色：{user?.role === "admin" ? "管理员" : "普通账号"}
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          <GroupsCard state={state} />

          <div className="card">
            <div className="card-header">
              <div>
                <div className="card-title flex items-center gap-2">
                  <UserCog className="h-4 w-4" /> 系统账号
                </div>
                <div className="card-subtitle">
                  lokta 主站账号首次 SSO 登录自动建号；本地管理员账号为应急登录入口
                </div>
              </div>
            </div>
            <div className="card-body p-0">
              <AccountTable state={state} />
            </div>
          </div>
        </div>
      )}

      <p className="mt-4 flex items-center gap-1.5 text-xs text-text-tertiary">
        <ShieldCheck className="h-3.5 w-3.5" />
        管理员可执行导出、发布与账号/用户组设置；普通账号的查看权限来自绑定的用户组（下载补丁 / 坐骑
        / 宠物 / NPC），未绑定用户组无查看权限，仅含「下载补丁」的用户组可查看补丁分发页。
        用户组与账号绑定变更实时生效，无需重新登录。 首次部署的 admin
        账号请在侧边栏「修改密码」中更新初始密码。
      </p>

      <CreateAccountDialog state={state} />
      <ResetPasswordDialog state={state} />
      <GroupDialog state={state} />
    </div>
  );
}
