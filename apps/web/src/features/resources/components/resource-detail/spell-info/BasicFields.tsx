import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { NumberInput } from "@/features/resources/components/form/NumberInput";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import type { ResourceFormState } from "@/features/resources/hooks/useResourceForm";
import { cn } from "@/shared/utils";
import { IconEditor } from "../IconEditor";
import { IdOriginBadge } from "../IdOriginBadge";
import { isRequiredEmpty, REQUIRED_FIELD_HINT } from "@/features/resources/requiredFields";

interface BasicFieldsProps {
  form: ResourceFormState;
  iconNames: string[];
  onOpenIconPicker: () => void;
  compact?: boolean;
}

export function BasicFields({ form, iconNames, onOpenIconPicker, compact }: BasicFieldsProps) {
  const {
    spellIcon,
    setSpellIcon,
    spellWowheadUrl,
    setSpellWowheadUrl,
    spellDbc,
    setSpellDbc,
    spellDb,
    setSpellDb,
  } = form;

  const spellIdInvalid = isRequiredEmpty(spellDbc.id);
  const creatureEntryInvalid = isRequiredEmpty(spellDb.entry);

  return (
    <>
      <div className="flex items-start gap-3">
        <IconEditor
          label="Spell 图标"
          value={spellIcon}
          iconNames={iconNames}
          onChange={setSpellIcon}
          onOpenPicker={onOpenIconPicker}
          compact
        />
        <div className="grid flex-1 gap-3 sm:grid-cols-2">
          <FormGroup
            label={
              <>
                DBC ID{" "}
                <IdOriginBadge value={spellDbc.id} type="spell" wowheadUrl={spellWowheadUrl} />
              </>
            }
            compact={compact}
            hint={
              <FieldHint description="自定义坐骑法术 ID，按 80000+资源ID 生成，注意避开官方法术段位" />
            }
            error={spellIdInvalid ? REQUIRED_FIELD_HINT : undefined}
          >
            <NumberInput
              value={spellDbc.id}
              onChange={(v) => setSpellDbc((prev) => ({ ...prev, id: v }))}
              compact={compact}
              invalid={spellIdInvalid}
            />
          </FormGroup>
          <FormGroup
            label={<>DB entry</>}
            compact={compact}
            hint={
              <FieldHint description="数据库侧挂骑生物 entry（creature_template.entry），自定义段 9140000+资源ID，法术 Visual ID 默认跟随此值" />
            }
            error={creatureEntryInvalid ? REQUIRED_FIELD_HINT : undefined}
          >
            <NumberInput
              value={spellDb.entry}
              onChange={(v) => setSpellDb((prev) => ({ ...prev, entry: v }))}
              compact={compact}
              invalid={creatureEntryInvalid}
            />
          </FormGroup>
        </div>
      </div>

      <FormGroup
        label="Wowhead 法术页 URL"
        compact={compact}
        hint={
          <FieldHint description="官方法术页链接（wowhead.com/spell=ID），用于数据核对与官方信息补全" />
        }
      >
        <input
          type="text"
          className={cn(compact ? "form-input-compact" : "form-input")}
          value={spellWowheadUrl}
          onChange={(e) => setSpellWowheadUrl(e.target.value)}
          placeholder="https://www.wowhead.com/spell=..."
        />
      </FormGroup>
    </>
  );
}
