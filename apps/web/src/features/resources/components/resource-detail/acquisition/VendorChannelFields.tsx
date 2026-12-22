import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { NumberInput } from "@/features/resources/components/form/NumberInput";
import { normalizeInt } from "@/features/resources/lib/detailHelpers";
import type { ResourceAcquisition } from "@/shared/types";

type VendorChannel = Extract<ResourceAcquisition, { channel: "vendor" }>;

interface VendorChannelFieldsProps {
  channel: VendorChannel;
  onChange: (patch: Partial<VendorChannel>) => void;
  compact?: boolean;
}

export function VendorChannelFields({ channel, onChange, compact }: VendorChannelFieldsProps) {
  return (
    <div className="grid gap-2 sm:grid-cols-4">
      <FormGroup label="商人 NPC Entry" compact={compact}>
        <NumberInput
          value={channel.npc_entry}
          onChange={(v) => onChange({ npc_entry: normalizeInt(v) ?? 0 })}
          compact={compact}
        />
      </FormGroup>
      <FormGroup
        label="Extended Cost"
        compact={compact}
        hint={<FieldHint description="ItemExtendedCost.dbc 档位 ID；0 = 金币直售" />}
      >
        <NumberInput
          value={channel.extended_cost}
          onChange={(v) => onChange({ extended_cost: normalizeInt(v) ?? 0 })}
          compact={compact}
        />
      </FormGroup>
      <FormGroup label="最大数量" compact={compact}>
        <NumberInput
          value={channel.maxcount}
          onChange={(v) => onChange({ maxcount: normalizeInt(v) ?? 0 })}
          compact={compact}
        />
      </FormGroup>
      <FormGroup label="刷新间隔" compact={compact}>
        <NumberInput
          value={channel.incrtime}
          onChange={(v) => onChange({ incrtime: normalizeInt(v) ?? 0 })}
          compact={compact}
        />
      </FormGroup>
    </div>
  );
}
