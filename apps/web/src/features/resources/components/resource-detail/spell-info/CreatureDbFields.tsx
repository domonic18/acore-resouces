import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { NumberInput } from "@/features/resources/components/form/NumberInput";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { useFieldReference } from "@/features/resources/hooks/useFieldReference";
import type { ResourceFormState } from "@/features/resources/hooks/useResourceForm";
import { cn } from "@/shared/utils";
import { isRequiredEmpty, REQUIRED_FIELD_HINT } from "@/features/resources/requiredFields";
import type { Resource } from "@/shared/types";

interface CreatureDbFieldsProps {
  form: ResourceFormState;
  resourceType: Resource["resource_type"];
  compact?: boolean;
}

export function CreatureDbFields({ form, resourceType, compact }: CreatureDbFieldsProps) {
  const getReference = useFieldReference(resourceType);
  const minLevelRefValue = getReference("db.creature_template.minlevel")?.value ?? null;
  const maxLevelRefValue = getReference("db.creature_template.maxlevel")?.value ?? null;

  const { spellDb, setSpellDb } = form;
  const creatureNameInvalid = isRequiredEmpty(spellDb.name);

  return (
    <div className="rounded-md border border-border bg-bg-surface/50 p-3">
      <h4 className="mb-2 text-xs font-semibold text-text-secondary">
        Spell 数据库（creature_template）
      </h4>
      <div className="grid gap-2 sm:grid-cols-2">
        <FormGroup
          label="name"
          compact={compact}
          hint={<FieldHint description="坐骑生物在游戏中的名称，建议与官方译名一致" />}
          error={creatureNameInvalid ? REQUIRED_FIELD_HINT : undefined}
        >
          <input
            type="text"
            className={cn(
              compact ? "form-input-compact" : "form-input",
              creatureNameInvalid && "form-input-invalid",
            )}
            aria-invalid={creatureNameInvalid || undefined}
            value={String(spellDb.name ?? "")}
            onChange={(e) =>
              setSpellDb((prev) => ({
                ...prev,
                name: e.target.value,
              }))
            }
          />
        </FormGroup>
        <FormGroup
          label="modelid1"
          compact={compact}
          hint={
            <FieldHint description="生物主显示信息 ID，引用 CreatureDisplayInfo 记录（140000+资源ID 段）" />
          }
        >
          <NumberInput
            value={spellDb.modelid1}
            onChange={(v) => setSpellDb((prev) => ({ ...prev, modelid1: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="modelid2"
          compact={compact}
          hint={<FieldHint description="生物备用显示信息 ID，无备选模型时留 0" />}
        >
          <NumberInput
            value={spellDb.modelid2}
            onChange={(v) => setSpellDb((prev) => ({ ...prev, modelid2: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="minlevel"
          compact={compact}
          hint={
            <FieldHint
              description="生物最低等级，坐骑模板常见值 1"
              reference={getReference("db.creature_template.minlevel")}
              onApply={
                minLevelRefValue !== null
                  ? () =>
                      setSpellDb((prev) => ({
                        ...prev,
                        minlevel: Number(minLevelRefValue),
                      }))
                  : undefined
              }
            />
          }
        >
          <NumberInput
            value={spellDb.minlevel}
            onChange={(v) => setSpellDb((prev) => ({ ...prev, minlevel: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="maxlevel"
          compact={compact}
          hint={
            <FieldHint
              description="生物最高等级，坐骑模板常见值 2"
              reference={getReference("db.creature_template.maxlevel")}
              onApply={
                maxLevelRefValue !== null
                  ? () =>
                      setSpellDb((prev) => ({
                        ...prev,
                        maxlevel: Number(maxLevelRefValue),
                      }))
                  : undefined
              }
            />
          }
        >
          <NumberInput
            value={spellDb.maxlevel}
            onChange={(v) => setSpellDb((prev) => ({ ...prev, maxlevel: v }))}
            compact={compact}
          />
        </FormGroup>
      </div>
    </div>
  );
}
