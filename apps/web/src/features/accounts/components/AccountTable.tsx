import { KeyRound, Trash2 } from "lucide-react";
import type { AccountsPageState } from "@/features/accounts/hooks/useAccountsPage";
import { permissionLabels, ROLE_BADGE } from "@/features/accounts/lib/constants";
import { Badge } from "@/shared/components/ui/Badge";
import { formatDateTime } from "@/shared/format";

interface AccountTableProps {
  state: AccountsPageState;
}

export function AccountTable({ state }: AccountTableProps) {
  const {
    user,
    data,
    isLoading,
    isError,
    error,
    groups,
    setRole,
    setGroup,
    deleteAccount,
    handleDelete,
    openReset,
  } = state;

  if (isLoading) {
    return <div className="py-12 text-center text-sm text-text-tertiary">加载中...</div>;
  }

  if (isError) {
    return (
      <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
        {error instanceof Error ? error.message : "账号列表加载失败"}
      </div>
    );
  }

  if (!data || data.length === 0) {
    return <div className="py-12 text-center text-sm text-text-tertiary">未找到匹配的账号</div>;
  }

  return (
    <>
      {setGroup.isError ? (
        <div className="mx-4 mt-3 rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
          {setGroup.error instanceof Error ? setGroup.error.message : "用户组绑定失败"}
        </div>
      ) : null}
      <div className="table-scroll">
        <table className="data-table w-full">
          <thead>
            <tr>
              <th>账号</th>
              <th className="w-28">角色</th>
              <th className="w-56">用户组</th>
              <th className="w-44">创建时间</th>
              <th className="w-44">最后登录</th>
              <th className="w-56">操作</th>
            </tr>
          </thead>
          <tbody>
            {data.map((account) => {
              const isSelf = account.account_id === user?.account_id;
              const isPortal = account.portal_user_id !== null;
              return (
                <tr key={account.account_id}>
                  <td>
                    <div className="flex items-center gap-1.5">
                      <span className="font-medium">{account.username}</span>
                      <Badge tone={isPortal ? "cyan" : "gray"}>{isPortal ? "主站" : "本地"}</Badge>
                      {isSelf ? <Badge tone="cyan">当前登录</Badge> : null}
                    </div>
                  </td>
                  <td>
                    {isSelf ? (
                      <Badge tone={ROLE_BADGE[account.role] ?? "gray"}>
                        {account.role === "admin" ? "管理员" : "普通账号"}
                      </Badge>
                    ) : (
                      <select
                        className="form-input py-1 text-xs"
                        value={account.role}
                        disabled={setRole.isPending}
                        onChange={(e) =>
                          setRole.mutate({
                            accountId: account.account_id,
                            role: e.target.value as "admin" | "viewer",
                          })
                        }
                      >
                        <option value="admin">管理员</option>
                        <option value="viewer">普通账号</option>
                      </select>
                    )}
                  </td>
                  <td>
                    {account.role === "admin" ? (
                      <span className="text-xs text-text-tertiary">全部（管理员）</span>
                    ) : (
                      <select
                        className="form-input py-1 text-xs"
                        aria-label={`${account.username} 的用户组`}
                        value={account.group_id ?? ""}
                        disabled={setGroup.isPending}
                        onChange={(e) =>
                          setGroup.mutate({
                            accountId: account.account_id,
                            groupId: e.target.value === "" ? null : Number(e.target.value),
                          })
                        }
                      >
                        <option value="">未分组（无查看权限）</option>
                        {groups.map((group) => (
                          <option key={group.group_id} value={group.group_id}>
                            {`${group.name}（${permissionLabels(group.permissions)}）`}
                          </option>
                        ))}
                      </select>
                    )}
                  </td>
                  <td className="text-text-tertiary">
                    {formatDateTime(account.created_at, "从未登录")}
                  </td>
                  <td className="text-text-tertiary">
                    {formatDateTime(account.last_login_at, "从未登录")}
                  </td>
                  <td>
                    <div className="flex items-center gap-1.5">
                      {isPortal ? (
                        <span className="text-xs text-text-tertiary">主站账号</span>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          title="重置密码"
                          onClick={() => openReset(account)}
                        >
                          <KeyRound className="h-3.5 w-3.5" /> 重置密码
                        </button>
                      )}
                      {isSelf ? (
                        <span className="text-xs text-text-tertiary">不可删除</span>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm text-danger"
                          title="删除账号"
                          disabled={deleteAccount.isPending}
                          onClick={() => handleDelete(account)}
                        >
                          <Trash2 className="h-3.5 w-3.5" /> 删除
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
