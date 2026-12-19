import { Pencil, Plus, Trash2, Users } from "lucide-react";
import type { AccountsPageState } from "@/features/accounts/hooks/useAccountsPage";
import { permissionLabels } from "@/features/accounts/lib/constants";

interface GroupsCardProps {
  state: AccountsPageState;
}

/** 用户组管理：查看权限预设的列表与增删改入口。 */
export function GroupsCard({ state }: GroupsCardProps) {
  const {
    groups,
    groupsLoading,
    groupsError,
    groupError,
    groupDeleting,
    openCreateGroup,
    openEditGroup,
    handleDeleteGroup,
  } = state;

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div className="card-title flex items-center gap-2">
            <Users className="h-4 w-4" /> 用户组
          </div>
          <div className="card-subtitle">
            查看权限预设：账号绑定用户组后获得对应权限，未分组无查看权限；含「下载补丁」才可查看补丁
          </div>
        </div>
        <button type="button" className="btn btn-primary btn-sm" onClick={openCreateGroup}>
          <Plus className="h-4 w-4" /> 新建用户组
        </button>
      </div>
      <div className="card-body p-0">
        {groupError ? (
          <div className="mx-4 mt-3 rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
            {groupError}
          </div>
        ) : null}
        {groupsLoading ? (
          <div className="py-8 text-center text-sm text-text-tertiary">加载中...</div>
        ) : groupsError ? (
          <div className="mx-4 my-3 rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
            {groupsError}
          </div>
        ) : groups.length === 0 ? (
          <div className="px-4 py-8 text-center text-sm text-text-tertiary">
            暂无用户组，点击右上角「新建用户组」创建
          </div>
        ) : (
          <div className="table-scroll">
            <table className="data-table w-full">
              <thead>
                <tr>
                  <th>名称</th>
                  <th>查看权限</th>
                  <th className="w-24">成员数</th>
                  <th className="w-44">操作</th>
                </tr>
              </thead>
              <tbody>
                {groups.map((group) => (
                  <tr key={group.group_id}>
                    <td className="font-medium">{group.name}</td>
                    <td className="text-xs text-text-secondary">
                      {permissionLabels(group.permissions)}
                    </td>
                    <td>{group.member_count}</td>
                    <td>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => openEditGroup(group)}
                        >
                          <Pencil className="h-3.5 w-3.5" /> 编辑
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm text-danger"
                          disabled={groupDeleting}
                          onClick={() => handleDeleteGroup(group)}
                        >
                          <Trash2 className="h-3.5 w-3.5" /> 删除
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
