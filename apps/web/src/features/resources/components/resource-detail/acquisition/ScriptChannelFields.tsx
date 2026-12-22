import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import type { ResourceAcquisition } from "@/shared/types";

type ScriptChannel = Extract<ResourceAcquisition, { channel: "script" }>;

interface ScriptChannelFieldsProps {
  channel: ScriptChannel;
  onChange: (patch: Partial<ScriptChannel>) => void;
  compact?: boolean;
}

export function ScriptChannelFields({ channel, onChange, compact }: ScriptChannelFieldsProps) {
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <FormGroup
        label="模块名"
        compact={compact}
        hint={
          <FieldHint description="发放该物品的模块脚本（如 mod-challenge-modes），仅记录展示" />
        }
      >
        <input
          type="text"
          className={compact ? "form-input-compact" : "form-input"}
          value={channel.module}
          onChange={(e) => onChange({ module: e.target.value })}
        />
      </FormGroup>
      <FormGroup label="备注" compact={compact}>
        <input
          type="text"
          className={compact ? "form-input-compact" : "form-input"}
          value={channel.note ?? ""}
          onChange={(e) => onChange({ note: e.target.value || null })}
        />
      </FormGroup>
    </div>
  );
}
