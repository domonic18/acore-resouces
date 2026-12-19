import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { STALE_TIME } from "@/shared/queryClient";
import { queryKeys } from "@/shared/queryKeys";
import {
  createAccount,
  createGroup,
  deleteAccount,
  deleteGroup,
  listAccounts,
  listGroups,
  resetAccountPassword,
  setAccountGroup,
  setAccountRole,
  updateGroup,
  type AccountCreateInput,
  type GroupInput,
  type LocalAccount,
  type UserGroup,
} from "@/shared/auth";

function replaceAccountInCaches(queryClient: QueryClient, updated: LocalAccount) {
  queryClient.setQueriesData<LocalAccount[]>(
    { queryKey: queryKeys.accounts.all() },
    (old) => old?.map((a) => (a.account_id === updated.account_id ? updated : a)) ?? old,
  );
}

export function useAccounts(search: string) {
  return useQuery({
    queryKey: queryKeys.accounts.list(search),
    queryFn: () => listAccounts(search, 100),
    staleTime: STALE_TIME.medium,
  });
}

export function useUserGroups() {
  return useQuery({
    queryKey: queryKeys.userGroups.all(),
    queryFn: listGroups,
    staleTime: STALE_TIME.medium,
  });
}

export function useSetAccountRole() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ accountId, role }: { accountId: number; role: "admin" | "viewer" }) =>
      setAccountRole(accountId, role),
    onSuccess: (updated: LocalAccount) => replaceAccountInCaches(queryClient, updated),
  });
}

export function useSetAccountGroup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ accountId, groupId }: { accountId: number; groupId: number | null }) =>
      setAccountGroup(accountId, groupId),
    onSuccess: (updated: LocalAccount) => {
      replaceAccountInCaches(queryClient, updated);
      queryClient.invalidateQueries({ queryKey: queryKeys.userGroups.all() });
    },
  });
}

export function useCreateAccount() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: AccountCreateInput) => createAccount(input),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() });
    },
  });
}

export function useResetAccountPassword() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ accountId, password }: { accountId: number; password: string }) =>
      resetAccountPassword(accountId, password),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() });
    },
  });
}

export function useDeleteAccount() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (accountId: number) => deleteAccount(accountId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() });
      queryClient.invalidateQueries({ queryKey: queryKeys.userGroups.all() });
    },
  });
}

export function useCreateGroup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: GroupInput) => createGroup(input),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.userGroups.all() });
    },
  });
}

export function useUpdateGroup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ groupId, input }: { groupId: number; input: GroupInput }) =>
      updateGroup(groupId, input),
    onSuccess: (updated: UserGroup) => {
      queryClient.setQueryData<UserGroup[]>(
        queryKeys.userGroups.all(),
        (old) => old?.map((g) => (g.group_id === updated.group_id ? updated : g)) ?? old,
      );
      // 用户组改名/改权限后成员账号的 group_name 与生效权限变化，列表需刷新
      queryClient.invalidateQueries({ queryKey: queryKeys.accounts.all() });
    },
  });
}

export function useDeleteGroup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (groupId: number) => deleteGroup(groupId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.userGroups.all() });
    },
  });
}
