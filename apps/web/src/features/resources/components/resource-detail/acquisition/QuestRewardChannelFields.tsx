import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { NumberInput } from "@/features/resources/components/form/NumberInput";
import { normalizeInt } from "@/features/resources/lib/detailHelpers";
import type { ResourceAcquisition } from "@/shared/types";

type QuestRewardChannel = Extract<ResourceAcquisition, { channel: "quest_reward" }>;

interface QuestRewardChannelFieldsProps {
  channel: QuestRewardChannel;
  onChange: (patch: Partial<QuestRewardChannel>) => void;
  compact?: boolean;
}

export function QuestRewardChannelFields({
  channel,
  onChange,
  compact,
}: QuestRewardChannelFieldsProps) {
  return (
    <div className="grid gap-2 sm:grid-cols-3">
      <FormGroup label="任务 ID" compact={compact}>
        <NumberInput
          value={channel.quest_id}
          onChange={(v) => onChange({ quest_id: normalizeInt(v) ?? 0 })}
          compact={compact}
        />
      </FormGroup>
      <FormGroup label="奖励槽位" compact={compact}>
        <select
          className={compact ? "form-select-compact" : "form-select"}
          value={channel.slot}
          onChange={(e) => onChange({ slot: Number(e.target.value) })}
        >
          {[1, 2, 3, 4].map((slot) => (
            <option key={slot} value={slot}>
              RewardItem{slot}
            </option>
          ))}
        </select>
      </FormGroup>
      <FormGroup label="数量" compact={compact}>
        <NumberInput
          value={channel.count}
          onChange={(v) => onChange({ count: normalizeInt(v) ?? 1 })}
          compact={compact}
        />
      </FormGroup>
      <FormGroup
        label="备注"
        compact={compact}
        hint={<FieldHint description="仅记录展示，不参与导出" />}
      >
        <input
          type="text"
          className={compact ? "form-input-compact" : "form-input"}
          value={channel.note ?? ""}
          onChange={(e) => onChange({ note: e.target.value || null })}
        />
      </FormGroup>
      <FormGroup
        label="卸下（detach）"
        compact={compact}
        hint={
          <FieldHint description="勾选后导出时把该槽清零（仅槽内仍是本物品时生效），用于退役误挂接" />
        }
      >
        <label className="flex items-center gap-2 py-1.5 text-xs text-text-secondary">
          <input
            type="checkbox"
            className="h-3.5 w-3.5 accent-blue-500"
            checked={channel.detach}
            onChange={(e) => onChange({ detach: e.target.checked })}
          />
          卸下该任务奖励槽
        </label>
      </FormGroup>
    </div>
  );
}
