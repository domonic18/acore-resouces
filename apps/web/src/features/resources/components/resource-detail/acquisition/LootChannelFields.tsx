import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { NumberInput } from "@/features/resources/components/form/NumberInput";
import { percentToRate, rateToPercent } from "@/features/resources/lib/itemChannels";
import { normalizeInt } from "@/features/resources/lib/detailHelpers";
import type { ResourceAcquisition } from "@/shared/types";

type LootChannel = Extract<ResourceAcquisition, { channel: "loot" }>;

interface LootChannelFieldsProps {
  channel: LootChannel;
  onChange: (patch: Partial<LootChannel>) => void;
  compact?: boolean;
}

export function LootChannelFields({ channel, onChange, compact }: LootChannelFieldsProps) {
  return (
    <div className="grid gap-2 sm:grid-cols-3">
      <FormGroup label="掉落源" compact={compact}>
        <select
          className={compact ? "form-select-compact" : "form-select"}
          value={channel.source}
          onChange={(e) => onChange({ source: e.target.value as LootChannel["source"] })}
        >
          <option value="creature">creature</option>
          <option value="gameobject">gameobject</option>
        </select>
      </FormGroup>
      <FormGroup label="Entry" compact={compact}>
        <NumberInput
          value={channel.entry}
          onChange={(v) => onChange({ entry: normalizeInt(v) ?? 0 })}
          compact={compact}
        />
      </FormGroup>
      <FormGroup
        label="掉率 (%)"
        compact={compact}
        hint={
          <FieldHint description="百分比数值，如 3 表示 3% 掉率；保存时转为 YAML 小数（0.03）" />
        }
      >
        <NumberInput
          value={rateToPercent(channel.rate)}
          onChange={(v) => onChange({ rate: percentToRate(v) })}
          compact={compact}
        />
      </FormGroup>
      <FormGroup label="副本" compact={compact}>
        <input
          type="text"
          className={compact ? "form-input-compact" : "form-input"}
          value={channel.instance ?? ""}
          onChange={(e) => onChange({ instance: e.target.value || null })}
        />
      </FormGroup>
      <FormGroup label="Boss" compact={compact}>
        <input
          type="text"
          className={compact ? "form-input-compact" : "form-input"}
          value={channel.boss ?? ""}
          onChange={(e) => onChange({ boss: e.target.value || null })}
        />
      </FormGroup>
      <div className="grid grid-cols-3 gap-2">
        <FormGroup label="最少" compact={compact}>
          <NumberInput
            value={channel.min_count}
            onChange={(v) => onChange({ min_count: normalizeInt(v) ?? 1 })}
            compact={compact}
          />
        </FormGroup>
        <FormGroup label="最多" compact={compact}>
          <NumberInput
            value={channel.max_count}
            onChange={(v) => onChange({ max_count: normalizeInt(v) ?? 1 })}
            compact={compact}
          />
        </FormGroup>
        <FormGroup label="LootMode" compact={compact}>
          <NumberInput
            value={channel.loot_mode}
            onChange={(v) => onChange({ loot_mode: normalizeInt(v) ?? 1 })}
            compact={compact}
          />
        </FormGroup>
      </div>
    </div>
  );
}
