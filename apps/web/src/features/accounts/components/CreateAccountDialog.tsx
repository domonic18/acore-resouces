import type { AccountsPageState } from "@/features/accounts/hooks/useAccountsPage";
import { PermissionCheckboxes } from "@/features/accounts/components/PermissionCheckboxes";
import { Dialog } from "@/shared/components/ui/Dialog";

interface CreateAccountDialogProps {
  state: AccountsPageState;
}

export function CreateAccountDialog({ state }: CreateAccountDialogProps) {
  const { createOpen, setCreateOpen, form, setForm, formError, createAccount, handleCreate } =
    state;

  return (
    <Dialog
      open={createOpen}
      onClose={() => setCreateOpen(false)}
      title="新建账号"
      subtitle="账号将同时用于资源系统与补丁分发站登录"
      size="sm"
    >
      <form onSubmit={handleCreate} className="flex flex-col gap-4">
        <div className="flex flex-col gap-1.5">
          <label className="form-label" htmlFor="account-username">
            用户名
          </label>
          <input
            id="account-username"
            className="form-input"
            value={form.username}
            onChange={(e) => setForm((f) => ({ ...f, username: e.target.value }))}
            placeholder="登录用户名（不区分大小写）"
            autoComplete="off"
            autoFocus
            required
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <label className="form-label" htmlFor="account-password">
            密码
          </label>
          <input
            id="account-password"
            className="form-input"
            type="password"
            value={form.password}
            onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
            placeholder="至少 8 位"
            autoComplete="new-password"
            required
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <label className="form-label" htmlFor="account-role">
            角色
          </label>
          <select
            id="account-role"
            className="form-input"
            value={form.role}
            onChange={(e) => setForm((f) => ({ ...f, role: e.target.value }))}
          >
            <option value="viewer">普通账号（仅查看）</option>
            <option value="admin">管理员（可导出/发布/管理账号）</option>
          </select>
        </div>
        {form.role === "viewer" ? (
          <div className="flex flex-col gap-1.5">
            <span className="form-label">查看权限</span>
            <PermissionCheckboxes
              value={form.permissions}
              onChange={(permissions) => setForm((f) => ({ ...f, permissions }))}
            />
            <span className="text-[11px] text-text-tertiary">
              管理员隐式拥有全部权限；普通账号勾选后才可见对应页面
            </span>
          </div>
        ) : null}
        {formError ? (
          <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
            {formError}
          </div>
        ) : null}
        <button
          type="submit"
          className="btn btn-primary justify-center"
          disabled={createAccount.isPending || !form.username.trim() || !form.password}
        >
          {createAccount.isPending ? "创建中…" : "创建账号"}
        </button>
      </form>
    </Dialog>
  );
}
