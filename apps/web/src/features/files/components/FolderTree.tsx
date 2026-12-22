import type { MouseEvent } from "react";
import {
  AlertCircle,
  Box,
  ChevronDown,
  ChevronRight,
  Ellipsis,
  File,
  Folder,
  Image,
  Loader2,
} from "lucide-react";
import { cn } from "@/shared/utils";
import { useFileTreeChildren } from "@/features/files/hooks/useFileTreeChildren";
import type { FileRoot, FileTreeNode } from "@/shared/files";

interface FolderTreeProps {
  nodes: FileTreeNode[];
  root: FileRoot;
  selectedPath?: string;
  onSelectFile: (node: FileTreeNode) => void;
  isExpanded: (path: string) => boolean;
  onToggle: (path: string) => void;
  /** 右键 / 「⋯」入口（坐标为视口像素）；不传则不渲染任何删除 / 重命名入口 */
  onEntryMenu?: (node: FileTreeNode, x: number, y: number) => void;
}

function getFileIcon(name: string) {
  const lower = name.toLowerCase();
  if (/\.(png|jpg|jpeg|webp|gif|blp)$/i.test(lower)) {
    return <Image className="h-4 w-4 text-accent" />;
  }
  if (lower.endsWith(".m2")) return <Box className="h-4 w-4 text-purple-400" />;
  return <File className="h-4 w-4 text-text-tertiary" />;
}

interface TreeNodeProps {
  node: FileTreeNode;
  root: FileRoot;
  depth?: number;
  selectedPath?: string;
  onSelectFile: (node: FileTreeNode) => void;
  isExpanded: (path: string) => boolean;
  onToggle: (path: string) => void;
  onEntryMenu?: (node: FileTreeNode, x: number, y: number) => void;
}

function TreeNode({
  node,
  root,
  depth = 0,
  selectedPath,
  onSelectFile,
  isExpanded,
  onToggle,
  onEntryMenu,
}: TreeNodeProps) {
  const isDirectory = node.type === "directory";
  const expanded = isDirectory && isExpanded(node.path);
  const isSelected = selectedPath === node.path;
  const knownChildren = node.children;
  const hasKnownChildren = knownChildren !== undefined;
  const initialEmpty = hasKnownChildren && knownChildren.length === 0;
  const shouldFetch = isDirectory && expanded && !hasKnownChildren;

  const { data, isLoading, error, refetch } = useFileTreeChildren(root, node.path, shouldFetch);

  const children = data?.children ?? knownChildren;
  const hasChildren = isDirectory && (children?.length ?? 0) > 0;
  const showChevron = isDirectory && (!hasKnownChildren || hasChildren || initialEmpty);
  // 顶层条目后端一律禁止改名 / 删除，不渲染入口
  const canOperate = onEntryMenu !== undefined && depth > 0;

  function handleClick() {
    if (isDirectory) {
      onToggle(node.path);
      return;
    }
    onSelectFile(node);
  }

  function handleContextMenu(event: MouseEvent) {
    event.preventDefault();
    onEntryMenu?.(node, event.clientX, event.clientY);
  }

  function handleMoreClick(event: MouseEvent) {
    event.stopPropagation();
    const rect = event.currentTarget.getBoundingClientRect();
    onEntryMenu?.(node, rect.left, rect.bottom + 4);
  }

  return (
    <div>
      <div className="group relative">
        <button
          type="button"
          className={cn(
            "file-tree-item w-full",
            isDirectory && "hover:bg-bg-hover",
            isSelected && "bg-accent-soft text-accent",
            canOperate && "pr-10 lg:pr-8",
          )}
          style={{ paddingLeft: `calc(12px + ${depth} * var(--tree-indent))` }}
          onClick={handleClick}
          onContextMenu={canOperate ? handleContextMenu : undefined}
          aria-expanded={isDirectory ? expanded : undefined}
        >
          {showChevron ? (
            expanded ? (
              <ChevronDown className="h-4 w-4 text-text-tertiary" />
            ) : (
              <ChevronRight className="h-4 w-4 text-text-tertiary" />
            )
          ) : (
            <span className="h-4 w-4" />
          )}
          {isDirectory ? <Folder className="h-4 w-4 text-accent" /> : getFileIcon(node.name)}
          <span className="truncate text-left">{node.name}</span>
          {node.truncated && <span className="ml-1 text-[10px] text-text-tertiary">截断</span>}
        </button>
        {canOperate && (
          <button
            type="button"
            className="btn btn-icon btn-sm btn-ghost absolute top-1/2 right-1 -translate-y-1/2 lg:[@media(hover:hover)]:opacity-0 lg:[@media(hover:hover)]:group-hover:opacity-100 lg:[@media(hover:hover)]:focus-visible:opacity-100"
            aria-label={`更多操作：${node.name}`}
            aria-haspopup="menu"
            onClick={handleMoreClick}
          >
            <Ellipsis className="h-4 w-4" />
          </button>
        )}
      </div>
      {expanded && isDirectory && (
        <div>
          {isLoading && (
            <div
              className="flex items-center gap-2 py-2 text-sm text-text-tertiary"
              style={{ paddingLeft: `calc(28px + ${depth} * var(--tree-indent))` }}
            >
              <Loader2 className="h-4 w-4 animate-spin" />
              加载中...
            </div>
          )}
          {error && (
            <div
              className="flex items-center gap-2 py-2 text-sm text-danger"
              style={{ paddingLeft: `calc(28px + ${depth} * var(--tree-indent))` }}
            >
              <AlertCircle className="h-4 w-4" />
              加载失败
              <button
                type="button"
                className="ml-2 text-xs underline hover:text-danger/80"
                onClick={() => refetch()}
              >
                重试
              </button>
            </div>
          )}
          {!isLoading && !error && hasChildren && (
            <div>
              {(children ?? []).map((child) => (
                <TreeNode
                  key={child.path}
                  node={child}
                  root={root}
                  depth={depth + 1}
                  selectedPath={selectedPath}
                  onSelectFile={onSelectFile}
                  isExpanded={isExpanded}
                  onToggle={onToggle}
                  onEntryMenu={onEntryMenu}
                />
              ))}
            </div>
          )}
          {!isLoading && !error && initialEmpty && (
            <div
              className="py-2 text-sm text-text-tertiary"
              style={{ paddingLeft: `calc(28px + ${depth} * var(--tree-indent))` }}
            >
              空文件夹
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function FolderTree({
  nodes,
  root,
  selectedPath,
  onSelectFile,
  isExpanded,
  onToggle,
  onEntryMenu,
}: FolderTreeProps) {
  return (
    <div className="file-tree">
      {nodes.map((node) => (
        <TreeNode
          key={node.path}
          node={node}
          root={root}
          selectedPath={selectedPath}
          onSelectFile={onSelectFile}
          isExpanded={isExpanded}
          onToggle={onToggle}
          onEntryMenu={onEntryMenu}
        />
      ))}
    </div>
  );
}
