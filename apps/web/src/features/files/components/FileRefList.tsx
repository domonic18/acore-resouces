import type { FileRef } from "@/shared/types";

const KIND_LABEL: Record<FileRef["kind"], string> = {
  model_folder: "模型目录",
  model_name: "模型文件",
  texture_variation: "贴图替换槽",
  icon: "图标",
};

/** 引用某路径的资源清单（重命名 / 删除对话框共用） */
export function FileRefList({ references }: { references: FileRef[] }) {
  return (
    <ul className="max-h-40 divide-y divide-border overflow-y-auto rounded-md border border-border text-xs">
      {references.map((ref) => (
        <li
          key={`${ref.resource_type}-${ref.resource_id}-${ref.kind}-${ref.field ?? ""}`}
          className="flex items-baseline justify-between gap-3 px-3 py-1.5"
        >
          <span className="truncate text-text-primary">
            {ref.resource_type} #{ref.resource_id}
            {ref.resource_name ? ` ${ref.resource_name}` : ""}
          </span>
          <span className="shrink-0 text-text-tertiary">
            {KIND_LABEL[ref.kind]}
            {ref.field ? `（${ref.field}）` : ""}
          </span>
        </li>
      ))}
    </ul>
  );
}
