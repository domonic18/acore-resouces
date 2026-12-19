import type { AccountsPageState } from "@/features/accounts/hooks/useAccountsPage";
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
      title="新建本地管理员账号"
      subtitle="本地账号仅作应急登录入口；玩家账号经 lokta 主站登录自动创建，再在列表中绑定用户组"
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
