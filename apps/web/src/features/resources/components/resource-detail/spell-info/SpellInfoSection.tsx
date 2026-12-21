import { SectionCard } from "@/features/resources/components/form/SectionCard";
import type { ResourceFormState } from "@/features/resources/hooks/useResourceForm";
import type { Resource } from "@/shared/types";
import { BasicFields } from "./BasicFields";
import { CreatureDbFields } from "./CreatureDbFields";
import { SpellDbcFields } from "./SpellDbcFields";

interface SpellInfoSectionProps {
  /** useResourceForm 的表单状态（spellIcon / spellWowheadUrl / spellDbc / spellDb 等） */
  form: ResourceFormState;
  resourceType: Resource["resource_type"];
  iconNames: string[];
  movementType: string;
  onOpenIconPicker: () => void;
  compact?: boolean;
}

export function SpellInfoSection({
  form,
  resourceType,
  iconNames,
  movementType,
  onOpenIconPicker,
  compact,
}: SpellInfoSectionProps) {
  return (
    <SectionCard title="技能信息" compact={compact}>
      <div className="space-y-3">
        <BasicFields
          form={form}
          iconNames={iconNames}
          onOpenIconPicker={onOpenIconPicker}
          compact={compact}
        />
        <div className="grid gap-3 lg:grid-cols-2">
          <SpellDbcFields
            form={form}
            resourceType={resourceType}
            movementType={movementType}
            compact={compact}
          />
          <CreatureDbFields form={form} resourceType={resourceType} compact={compact} />
        </div>
      </div>
    </SectionCard>
  );
}
