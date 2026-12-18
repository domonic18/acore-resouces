import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import type { ResourceFormState } from "@/features/resources/hooks/useResourceForm";
import { BitmaskDropdown } from "@/features/resources/components/form/BitmaskDropdown";
import { CLASS_FLAGS, RACE_FLAGS } from "@/features/resources/lib/constants/requirementOptions";
import { normalizeInt } from "@/features/resources/lib/detailHelpers";

interface FlagsFieldsProps {
  form: ResourceFormState;
  compact?: boolean;
}

export function FlagsFields({ form, compact }: FlagsFieldsProps) {
  const { itemDb, setItemDb } = form;

  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <FormGroup
        label="AllowableClass"
        compact={compact}
        hint={<FieldHint description="可使用职业位掩码，-1 表示不限制（全职业）" />}
      >
        <BitmaskDropdown
          options={CLASS_FLAGS}
          value={normalizeInt(itemDb.AllowableClass)}
          onChange={(v) => setItemDb((prev) => ({ ...prev, AllowableClass: v }))}
        />
      </FormGroup>
      <FormGroup
        label="AllowableRace"
        compact={compact}
        hint={<FieldHint description="可使用种族位掩码，2047 表示全部种族可用" />}
      >
        <BitmaskDropdown
          options={RACE_FLAGS}
          value={normalizeInt(itemDb.AllowableRace)}
          onChange={(v) => setItemDb((prev) => ({ ...prev, AllowableRace: v }))}
        />
      </FormGroup>
    </div>
  );
}
