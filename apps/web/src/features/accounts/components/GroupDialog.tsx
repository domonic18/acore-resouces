import type { AccountsPageState } from "@/features/accounts/hooks/useAccountsPage";
import { PermissionCheckboxes } from "@/features/accounts/components/PermissionCheckboxes";
import { Dialog } from "@/shared/components/ui/Dialog";

interface GroupDialogProps {
  state: AccountsPageState;
}

/** 新建/编辑用户组弹窗：名称 + 权限预设勾选。 */
export function GroupDialog({ state }: GroupDialogProps) {
  const {
    groupDialogOpen,
    groupTarget,
    groupForm,
    setGroupForm,
    groupFormError,
    groupSaving,
    closeGroupDialog,
    handleGroupSubmit,
  } = state;
  const isEdit = groupTarget !== null;

  return (
    <Dialog
      open={groupDialogOpen}
      onClose={closeGroupDialog}
      title={isEdit ? "编辑用户组" : "新建用户组"}
      subtitle="选择该用户组包含的查看权限；绑定此组的账号将实时获得对应权限"
      size="sm"
    >
      <form onSubmit={handleGroupSubmit} className="flex flex-col gap-4">
        <div className="flex flex-col gap-1.5">
          <label className="form-label" htmlFor="group-name">
            名称
          </label>
          <input
            id="group-name"
            className="form-input"
            value={groupForm.name}
            onChange={(e) => setGroupForm((f) => ({ ...f, name: e.target.value }))}
            placeholder="如：补丁下载组"
            autoFocus
            required
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <span className="form-label">查看权限</span>
          <PermissionCheckboxes
            value={groupForm.permissions}
            onChange={(permissions) => setGroupForm((f) => ({ ...f, permissions }))}
          />
          <span className="text-[11px] text-text-tertiary">
            含「下载补丁」才能查看补丁分发页；管理员隐式拥有全部权限
          </span>
        </div>
        {groupFormError ? (
          <div className="rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
            {groupFormError}
          </div>
        ) : null}
        <button
          type="submit"
          className="btn btn-primary justify-center"
          disabled={groupSaving || !groupForm.name.trim()}
        >
          {groupSaving ? "保存中…" : isEdit ? "保存修改" : "创建用户组"}
        </button>
      </form>
    </Dialog>
  );
}
