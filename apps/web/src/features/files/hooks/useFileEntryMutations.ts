import { useMutation, useQueryClient } from "@tanstack/react-query";
import { deleteFileEntry, renameFileEntry } from "@/shared/files";
import { queryKeys } from "@/shared/queryKeys";
import type { FileRoot } from "@/shared/files";
import type { FileDeleteResult, FileRenameResult } from "@/shared/types";

export interface RenameEntryVariables {
  path: string;
  newName: string;
}

export interface DeleteEntryVariables {
  path: string;
  acknowledge: boolean;
}

interface MutationCallbacks {
  onRenamed?: (result: FileRenameResult, variables: RenameEntryVariables) => void;
  onDeleted?: (result: FileDeleteResult, variables: DeleteEntryVariables) => void;
}

/**
 * 资源目录条目的重命名 / 删除（移入回收站）。
 *
 * 成功后统一失效目录树与「从 YAML 推导」的资源查询：重命名会改写引用它的 YAML，
 * 删除只动磁盘（YAML 保留，资产缺失由既有校验暴露）。
 */
export function useFileEntryMutations(root: FileRoot, callbacks: MutationCallbacks) {
  const queryClient = useQueryClient();

  function invalidateDerived() {
    queryClient.invalidateQueries({ queryKey: queryKeys.files.trees() });
    queryClient.invalidateQueries({ queryKey: queryKeys.files.childrenAll() });
    queryClient.invalidateQueries({ queryKey: queryKeys.files.folderModelPreviews() });
    queryClient.invalidateQueries({ queryKey: queryKeys.resources.allLists() });
    queryClient.invalidateQueries({ queryKey: queryKeys.resources.details() });
    queryClient.invalidateQueries({ queryKey: queryKeys.resources.assetsAll() });
    queryClient.invalidateQueries({ queryKey: queryKeys.resources.modelPreviews() });
    queryClient.invalidateQueries({ queryKey: queryKeys.resources.resourcePreviews() });
    queryClient.invalidateQueries({ queryKey: queryKeys.resources.recents() });
    queryClient.invalidateQueries({ queryKey: queryKeys.resources.relationshipsAll() });
    queryClient.invalidateQueries({ queryKey: queryKeys.resources.flowsAll() });
    queryClient.invalidateQueries({ queryKey: queryKeys.patches.previews() });
  }

  const renameMutation = useMutation({
    mutationFn: (variables: RenameEntryVariables) =>
      renameFileEntry(root, variables.path, variables.newName),
    onSuccess: (result, variables) => {
      invalidateDerived();
      callbacks.onRenamed?.(result, variables);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (variables: DeleteEntryVariables) =>
      deleteFileEntry(root, variables.path, variables.acknowledge),
    onSuccess: (result, variables) => {
      invalidateDerived();
      callbacks.onDeleted?.(result, variables);
    },
  });

  return { renameMutation, deleteMutation };
}
