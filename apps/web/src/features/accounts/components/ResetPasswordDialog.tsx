import type { AccountsPageState } from "@/features/accounts/hooks/useAccountsPage";
import { Dialog } from "@/shared/components/ui/Dialog";

interface ResetPasswordDialogProps {
  state: AccountsPageState;
}

export function ResetPasswordDialog({ state }: ResetPasswordDialogProps) {
  const {
    resetTarget,
    setResetTarget,
    resetPassword,
    resetPasswordValue,
    setResetPasswordValue,
    resetError,
    handleReset,
  } = state;

  return (
    <Dialog
      open={resetTarget !== null}
      onClose={() => setResetTarget(null)}
      title="重置密码"
      size="sm"
    >
      <form onSubmit={handleReset} className="flex flex-col gap-4">
        <p className="text-xs text-text-tertiary">
          为账号「{resetTarget?.username}」设置新密码，无需旧密码。
        </p>
        <div className="flex flex-col gap-1.5">
          <label className="form-label" htmlFor="reset-password">
            新密码
          </label>
          <input
            id="reset-password"
            className="form-input"
            type="password"
            value={resetPasswordValue}
            onChange={(e) => setResetPasswordValue(e.target.value)}
            placeholder="至少 8 位"
            autoComplete="new-password"
            autoFocus
            required
          />
        </div>
        {resetError ? (
          <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
            {resetError}
          </div>
        ) : null}
        <button
          type="submit"
          className="btn btn-primary justify-center"
          disabled={resetPassword.isPending || !resetPasswordValue}
        >
          {resetPassword.isPending ? "重置中…" : "重置密码"}
        </button>
      </form>
    </Dialog>
  );
}
