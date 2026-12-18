import { SectionCard } from "@/features/resources/components/form/SectionCard";
import type { ResourceFormState } from "@/features/resources/hooks/useResourceForm";
import type { Resource } from "@/shared/types";
import { BasicFields } from "./BasicFields";
import { DbcFields } from "./DbcFields";
import { DbFields } from "./DbFields";
import { FlagsFields } from "./FlagsFields";
import { ItemStatsFields } from "./ItemStatsFields";
import { RidingFields } from "./RidingFields";

interface ItemInfoSectionProps {
  /** useResourceForm 的表单状态（itemIcon / itemWowheadUrl / itemDbc / itemDb 等） */
  form: ResourceFormState;
  resourceType: Resource["resource_type"];
  iconNames: string[];
  /** 实时法术 ID（跟随编辑中的 dbc.spell.id），用于 spellid_2 自动跟随 */
  linkedSpellId: number | null;
  onOpenIconPicker: () => void;
  onOpenDisplayPicker: () => void;
  onNavigateToLinkedSection?: () => void;
  compact?: boolean;
}

export function ItemInfoSection({
  form,
  resourceType,
  iconNames,
  linkedSpellId,
  onOpenIconPicker,
  onOpenDisplayPicker,
  onNavigateToLinkedSection,
  compact,
}: ItemInfoSectionProps) {
  return (
    <SectionCard title="物品信息" compact={compact}>
      <div className="space-y-3">
        <BasicFields
          form={form}
          resourceType={resourceType}
          iconNames={iconNames}
          onOpenIconPicker={onOpenIconPicker}
          onOpenDisplayPicker={onOpenDisplayPicker}
          compact={compact}
        />

        <div className="grid gap-3 lg:grid-cols-2">
          <DbcFields form={form} resourceType={resourceType} compact={compact} />
          <DbFields
            form={form}
            spellWowheadUrl={form.spellWowheadUrl}
            linkedSpellId={linkedSpellId}
            onNavigateToLinkedSection={onNavigateToLinkedSection}
            compact={compact}
          />
        </div>

        <ItemStatsFields form={form} compact={compact} />
        <RidingFields form={form} compact={compact} />
        <FlagsFields form={form} compact={compact} />
      </div>
    </SectionCard>
  );
}
