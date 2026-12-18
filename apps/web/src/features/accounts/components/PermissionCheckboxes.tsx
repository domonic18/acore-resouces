import { PERMISSION_DEFS } from "@/shared/auth";

/** 权限勾选组：viewer 行/建号表单共用 */
export function PermissionCheckboxes({
  value,
  disabled,
  onChange,
}: {
  value: string[];
  disabled?: boolean;
  onChange: (next: string[]) => void;
}) {
  return (
    <div className={`flex flex-wrap items-center gap-x-3 gap-y-1 ${disabled ? "opacity-60" : ""}`}>
      {PERMISSION_DEFS.map((def) => (
        <label
          key={def.code}
          className="flex cursor-pointer items-center gap-1 text-xs text-text-secondary"
        >
          <input
            type="checkbox"
            className="accent-accent"
            checked={value.includes(def.code)}
            disabled={disabled}
            onChange={(e) =>
              onChange(
                e.target.checked ? [...value, def.code] : value.filter((code) => code !== def.code),
              )
            }
          />
          {def.label}
        </label>
      ))}
    </div>
  );
}
