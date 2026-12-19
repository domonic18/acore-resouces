import { useState, type FormEvent } from "react";
import {
  useAccounts,
  useCreateAccount,
  useCreateGroup,
  useDeleteAccount,
  useDeleteGroup,
  useResetAccountPassword,
  useSetAccountGroup,
  useSetAccountRole,
  useUpdateGroup,
  useUserGroups,
} from "@/features/accounts/hooks/useAccounts";
import { useAuth } from "@/features/auth/hooks/useAuth";
import type { LocalAccount, UserGroup } from "@/shared/auth";

const EMPTY_CREATE_FORM = { username: "", password: "" };
const EMPTY_GROUP_FORM = { name: "", permissions: [] as string[] };

/** 账号权限页的状态与操作：账号查询/建号/改角色/绑定用户组/重置密码/删除 + 用户组 CRUD */
export function useAccountsPage() {
  const { user } = useAuth();
  const [search, setSearch] = useState("");
  const { data, isLoading, isError, error } = useAccounts(search);
  const groupsQuery = useUserGroups();
  const groups = groupsQuery.data ?? [];
  const setRole = useSetAccountRole();
  const setGroup = useSetAccountGroup();
  const createAccount = useCreateAccount();
  const resetPassword = useResetAccountPassword();
  const deleteAccount = useDeleteAccount();
  const createGroupMutation = useCreateGroup();
  const updateGroupMutation = useUpdateGroup();
  const deleteGroupMutation = useDeleteGroup();

  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState(EMPTY_CREATE_FORM);
  const [formError, setFormError] = useState("");
  const [resetTarget, setResetTarget] = useState<LocalAccount | null>(null);
  const [resetPasswordValue, setResetPasswordValue] = useState("");
  const [resetError, setResetError] = useState("");

  const [groupDialogOpen, setGroupDialogOpen] = useState(false);
  const [groupTarget, setGroupTarget] = useState<UserGroup | null>(null);
  const [groupForm, setGroupForm] = useState(EMPTY_GROUP_FORM);
  const [groupFormError, setGroupFormError] = useState("");
  const [groupError, setGroupError] = useState("");

  const isAdmin = user?.role === "admin";
  const groupSaving = createGroupMutation.isPending || updateGroupMutation.isPending;
  const groupsError = groupsQuery.isError
    ? groupsQuery.error instanceof Error
      ? groupsQuery.error.message
      : "用户组加载失败"
    : "";

  function handleCreate(event: FormEvent) {
    event.preventDefault();
    setFormError("");
    createAccount.mutate(
      { username: form.username.trim(), password: form.password },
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

  function openCreateGroup() {
    setGroupError("");
    setGroupTarget(null);
    setGroupForm(EMPTY_GROUP_FORM);
    setGroupFormError("");
    setGroupDialogOpen(true);
  }

  function openEditGroup(group: UserGroup) {
    setGroupError("");
    setGroupTarget(group);
    setGroupForm({ name: group.name, permissions: [...group.permissions] });
    setGroupFormError("");
    setGroupDialogOpen(true);
  }

  function closeGroupDialog() {
    if (groupSaving) return;
    setGroupDialogOpen(false);
  }

  function handleGroupSubmit(event: FormEvent) {
    event.preventDefault();
    setGroupFormError("");
    const input = { name: groupForm.name.trim(), permissions: groupForm.permissions };
    const callbacks = {
      onSuccess: () => {
        setGroupDialogOpen(false);
        setGroupTarget(null);
        setGroupForm(EMPTY_GROUP_FORM);
      },
      onError: (err: unknown) => setGroupFormError(err instanceof Error ? err.message : "保存失败"),
    };
    if (groupTarget) {
      updateGroupMutation.mutate({ groupId: groupTarget.group_id, input }, callbacks);
    } else {
      createGroupMutation.mutate(input, callbacks);
    }
  }

  function handleDeleteGroup(group: UserGroup) {
    if (!window.confirm(`确定删除用户组「${group.name}」？`)) return;
    setGroupError("");
    deleteGroupMutation.mutate(group.group_id, {
      onError: (err) => setGroupError(err instanceof Error ? err.message : "删除用户组失败"),
    });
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
    groups,
    groupsLoading: groupsQuery.isLoading,
    groupsError,
    setRole,
    setGroup,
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
    groupDialogOpen,
    groupTarget,
    groupForm,
    setGroupForm,
    groupFormError,
    groupSaving,
    groupError,
    groupDeleting: deleteGroupMutation.isPending,
    openCreateGroup,
    openEditGroup,
    closeGroupDialog,
    handleGroupSubmit,
    handleDeleteGroup,
  };
}

export type AccountsPageState = ReturnType<typeof useAccountsPage>;
