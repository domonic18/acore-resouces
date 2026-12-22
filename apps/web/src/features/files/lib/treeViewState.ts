/**
 * 资源目录树视图状态（展开清单 / 选中文件）的持久化与路径重映射纯函数。
 *
 * ``expanded`` 为 null 表示用户从未操作过展开：此时顶层目录全部展开（页面缺省态），
 * 首次切换 / 选中时才物化为显式清单。持久化按根目录（sources / resources）分别记忆。
 */

export interface TreeViewState {
  expanded: string[] | null;
  selectedPath: string | null;
}

const STORAGE_PREFIX = "file-tree-view:";
const STORAGE_VERSION = "v1";

export const DEFAULT_TREE_VIEW_STATE: TreeViewState = { expanded: null, selectedPath: null };

function storageKey(root: string): string {
  return `${STORAGE_PREFIX}${root}:${STORAGE_VERSION}`;
}

function isTreeViewState(value: unknown): value is TreeViewState {
  if (!value || typeof value !== "object") return false;
  const { expanded, selectedPath } = value as { expanded?: unknown; selectedPath?: unknown };
  const expandedOk =
    expanded === null || (Array.isArray(expanded) && expanded.every((p) => typeof p === "string"));
  return expandedOk && (selectedPath === null || typeof selectedPath === "string");
}

export function loadTreeViewState(root: string): TreeViewState {
  try {
    const raw = localStorage.getItem(storageKey(root));
    if (raw) {
      const parsed: unknown = JSON.parse(raw);
      if (isTreeViewState(parsed)) return parsed;
    }
  } catch {
    // 损坏的本地配置按缺省态处理
  }
  return DEFAULT_TREE_VIEW_STATE;
}

export function saveTreeViewState(root: string, state: TreeViewState): void {
  try {
    localStorage.setItem(storageKey(root), JSON.stringify(state));
  } catch {
    // localStorage 不可用时静默降级为会话内记忆
  }
}

/** path 是否等于 ancestor 或位于其下任意层级 */
export function isPathAtOrUnder(path: string, ancestor: string): boolean {
  return path === ancestor || path.startsWith(`${ancestor}/`);
}

/** 重命名后把等于 oldPath 或位于其下的路径改到新前缀，其余原样返回 */
export function remapPath(path: string, oldPath: string, newPath: string): string {
  if (path === oldPath) return newPath;
  if (path.startsWith(`${oldPath}/`)) return newPath + path.slice(oldPath.length);
  return path;
}

/** 祖先链（不含自身与根节点，由外到内）：sources/a/b → ["sources/a"]；顶层节点返回 [] */
export function ancestorsOf(path: string): string[] {
  const parts = path.split("/");
  return parts.slice(1, -1).map((_, index) => parts.slice(0, index + 2).join("/"));
}

/** 目录 / 文件改名后同步视图状态：展开清单与选中路径一并改到新前缀 */
export function applyRename(state: TreeViewState, oldPath: string, newPath: string): TreeViewState {
  return {
    expanded: state.expanded?.map((p) => remapPath(p, oldPath, newPath)) ?? null,
    selectedPath: state.selectedPath ? remapPath(state.selectedPath, oldPath, newPath) : null,
  };
}

/** 目标移入回收站后同步视图状态：展开清单剔除其下路径，选中项落在其下则清空 */
export function applyDelete(state: TreeViewState, removedPath: string): TreeViewState {
  return {
    expanded: state.expanded?.filter((p) => !isPathAtOrUnder(p, removedPath)) ?? null,
    selectedPath:
      state.selectedPath && isPathAtOrUnder(state.selectedPath, removedPath)
        ? null
        : state.selectedPath,
  };
}

/** 判断路径是否展开：清单为 null 时只有顶层目录展开 */
export function resolveExpanded(
  state: TreeViewState,
  topLevelDirs: readonly string[],
): ReadonlySet<string> {
  return new Set(state.expanded ?? topLevelDirs);
}

/** 切换展开态；首次操作把缺省的「顶层展开」物化为显式清单再增删 */
export function toggleExpanded(
  state: TreeViewState,
  path: string,
  topLevelDirs: readonly string[],
): TreeViewState {
  const expanded = resolveExpanded(state, topLevelDirs);
  const current = [...(state.expanded ?? topLevelDirs)];
  return {
    ...state,
    expanded: expanded.has(path) ? current.filter((p) => p !== path) : [...current, path],
  };
}

/** 选中文件并展开其全部祖先（保证选中项在树里可见）；传 null 只清空选中 */
export function selectPath(
  state: TreeViewState,
  path: string | null,
  topLevelDirs: readonly string[],
): TreeViewState {
  if (path === null) return { ...state, selectedPath: null };
  const current = new Set(state.expanded ?? topLevelDirs);
  for (const ancestor of ancestorsOf(path)) current.add(ancestor);
  return { expanded: [...current], selectedPath: path };
}
