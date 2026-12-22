/** 条目右键菜单：fixed 定位、按视口夹紧；外点击 / Escape / 滚动 / resize 关闭。 */

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Pencil, Trash2 } from "lucide-react";
import { cn } from "@/shared/utils";
import type { FileImpact } from "@/shared/types";
import type { FileTreeNode } from "@/shared/files";
import type { EntryMenuState } from "../hooks/useFileEntryActions";

interface FileContextMenuProps {
  menu: EntryMenuState;
  impact: FileImpact | undefined;
  impactError: string | null;
  onClose: () => void;
  onRename: (node: FileTreeNode) => void;
  onDelete: (node: FileTreeNode) => void;
}

const VIEWPORT_MARGIN = 8;

interface MenuItemProps {
  icon: ReactNode;
  label: string;
  danger?: boolean;
  disabled: boolean;
  reason: string | null;
  onClick: () => void;
}

function MenuItem({ icon, label, danger, disabled, reason, onClick }: MenuItemProps) {
  return (
    <button
      type="button"
      role="menuitem"
      disabled={disabled}
      className={cn(
        "flex w-full flex-col items-start gap-0.5 rounded px-2 py-1.5 text-left text-sm hover:bg-bg-hover disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:bg-transparent",
        danger ? "text-danger" : "text-text-primary",
      )}
      onClick={onClick}
    >
      <span className="flex items-center gap-2">
        {icon}
        {label}
      </span>
      {reason && <span className="pl-6 text-[11px] text-text-tertiary">{reason}</span>}
    </button>
  );
}

export function FileContextMenu({
  menu,
  impact,
  impactError,
  onClose,
  onRename,
  onDelete,
}: FileContextMenuProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState<{ x: number; y: number } | null>(null);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const { width, height } = el.getBoundingClientRect();
    setPosition({
      x: Math.max(VIEWPORT_MARGIN, Math.min(menu.x, window.innerWidth - width - VIEWPORT_MARGIN)),
      y: Math.max(VIEWPORT_MARGIN, Math.min(menu.y, window.innerHeight - height - VIEWPORT_MARGIN)),
    });
  }, [menu.x, menu.y]);

  useEffect(() => {
    function handlePointerDown(event: PointerEvent) {
      if (ref.current && !ref.current.contains(event.target as Node)) onClose();
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    function handleScroll() {
      onClose();
    }
    document.addEventListener("pointerdown", handlePointerDown, true);
    document.addEventListener("keydown", handleKeyDown);
    document.addEventListener("scroll", handleScroll, true);
    window.addEventListener("resize", handleScroll);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown, true);
      document.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("scroll", handleScroll, true);
      window.removeEventListener("resize", handleScroll);
    };
  }, [onClose]);

  const checking = impact === undefined && impactError === null;

  return (
    <div
      ref={ref}
      role="menu"
      aria-label={`${menu.node.name} 的操作`}
      className="fixed z-50 min-w-56 rounded-md border border-border bg-bg-elevated p-1 shadow-lg"
      style={{
        left: position?.x ?? 0,
        top: position?.y ?? 0,
        visibility: position ? "visible" : "hidden",
      }}
    >
      <div className="truncate px-2 py-1 text-xs text-text-tertiary" title={menu.node.path}>
        {menu.node.path}
      </div>
      <MenuItem
        icon={<Pencil className="h-4 w-4" />}
        label="重命名"
        disabled={checking || impactError !== null || impact?.rename_allowed !== true}
        reason={impact?.rename_allowed === false ? impact.rename_block_reason : null}
        onClick={() => onRename(menu.node)}
      />
      <MenuItem
        icon={<Trash2 className="h-4 w-4" />}
        label="删除（移入回收站）"
        danger
        disabled={checking || impactError !== null || impact?.delete_allowed !== true}
        reason={impact?.delete_allowed === false ? impact.delete_block_reason : null}
        onClick={() => onDelete(menu.node)}
      />
      {checking && <div className="px-2 py-1 text-xs text-text-tertiary">正在检查资源引用…</div>}
      {impactError && (
        <div className="px-2 py-1 text-xs text-danger">影响检查失败：{impactError}</div>
      )}
    </div>
  );
}
