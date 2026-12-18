import { useState, type FormEvent } from "react";
import {
  useAccounts,
  useCreateAccount,
  useDeleteAccount,
  useResetAccountPassword,
  useSetAccountPermissions,
  useSetAccountRole,
} from "@/features/accounts/hooks/useAccounts";
import { useAuth } from "@/features/auth/hooks/useAuth";
import type { LocalAccount } from "@/shared/auth";

const EMPTY_CREATE_FORM = {
  username: "",
  password: "",
  role: "viewer",
  permissions: ["dist"] as string[],
};

/** 账号权限页的状态与操作：查询、建号、改角色/权限、重置密码、删除 */
export function useAccountsPage() {
  const { user } = useAuth();
  const [search, setSearch] = useState("");
  const { data, isLoading, isError, error } = useAccounts(search);
  const setRole = useSetAccountRole();
  const setPermissions = useSetAccountPermissions();
  const createAccount = useCreateAccount();
  const resetPassword = useResetAccountPassword();
  const deleteAccount = useDeleteAccount();

  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState(EMPTY_CREATE_FORM);
  const [formError, setFormError] = useState("");
  const [resetTarget, setResetTarget] = useState<LocalAccount | null>(null);
  const [resetPasswordValue, setResetPasswordValue] = useState("");
  const [resetError, setResetError] = useState("");

  const isAdmin = user?.role === "admin";

  function handleCreate(event: FormEvent) {
    event.preventDefault();
    setFormError("");
    createAccount.mutate(
      {
        username: form.username.trim(),
        password: form.password,
        role: form.role as "admin" | "viewer",
        permissions: form.role === "admin" ? [] : form.permissions,
      },
      {
        onSuccess: () => {
          setCreateOpen(false);
          setForm(EMPTY_CREATE_FORM);
        },
        onError: (err) => setFormError(err instanceof Error ? err.message : "创建失败"),
      },
    );
  }

  function handleReset(event: FormEvent) {
    event.preventDefault();
    if (!resetTarget) return;
    setResetError("");
    resetPassword.mutate(
      { accountId: resetTarget.account_id, password: resetPasswordValue },
      {
        onSuccess: () => {
          setResetTarget(null);
          setResetPasswordValue("");
        },
        onError: (err) => setResetError(err instanceof Error ? err.message : "重置失败"),
      },
    );
  }

  function handleDelete(account: LocalAccount) {
    if (!window.confirm(`确定删除账号「${account.username}」？该操作不可恢复。`)) return;
    deleteAccount.mutate(account.account_id);
  }

  function openReset(account: LocalAccount) {
    setResetTarget(account);
    setResetPasswordValue("");
    setResetError("");
  }

  return {
    user,
    isAdmin,
    search,
    setSearch,
    data,
    isLoading,
    isError,
    error,
    setRole,
    setPermissions,
    createAccount,
    resetPassword,
    deleteAccount,
    createOpen,
    setCreateOpen,
    form,
    setForm,
    formError,
    resetTarget,
    setResetTarget,
    resetPasswordValue,
    setResetPasswordValue,
    resetError,
    handleCreate,
    handleReset,
    handleDelete,
    openReset,
  };
}

export type AccountsPageState = ReturnType<typeof useAccountsPage>;
