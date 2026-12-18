import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { useFieldReference } from "@/features/resources/hooks/useFieldReference";
import { OptionSelect } from "@/features/resources/components/form/OptionSelect";
import type { ResourceFormState } from "@/features/resources/hooks/useResourceForm";
import {
  ITEM_CLASS_OPTIONS,
  ITEM_SUBCLASS_OPTIONS,
  MATERIAL_OPTIONS,
  INVENTORY_TYPE_OPTIONS,
} from "@/features/resources/lib/constants/itemOptions";
import { normalizeInt } from "@/features/resources/lib/detailHelpers";
import type { Resource } from "@/shared/types";

interface DbcFieldsProps {
  form: ResourceFormState;
  resourceType: Resource["resource_type"];
  compact?: boolean;
}

export function DbcFields({ form, resourceType, compact }: DbcFieldsProps) {
  const getReference = useFieldReference(resourceType);
  const { itemDbc, setItemDbc } = form;

  return (
    <div className="rounded-md border border-border bg-bg-surface/50 p-3">
      <h4 className="mb-2 text-xs font-semibold text-text-secondary">Item DBC</h4>
      <div className="grid gap-2 sm:grid-cols-2">
        <FormGroup
          label="Class"
          compact={compact}
          hint={
            <FieldHint
              description="物品大类，坐骑固定为 15（杂项 Miscellaneous）"
              reference={getReference("dbc.item.class")}
              onApply={() => setItemDbc((prev) => ({ ...prev, class: 15 }))}
            />
          }
        >
          <OptionSelect
            options={ITEM_CLASS_OPTIONS}
            value={itemDbc.class}
            onChange={(v) => setItemDbc((prev) => ({ ...prev, class: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="SubClass"
          compact={compact}
          hint={
            <FieldHint
              description="物品子类，坐骑为 5（Mount），需与 Class 联动选择"
              reference={getReference("dbc.item.subclass")}
              onApply={() => setItemDbc((prev) => ({ ...prev, subclass: 5 }))}
            />
          }
        >
          <OptionSelect
            options={ITEM_SUBCLASS_OPTIONS[normalizeInt(itemDbc.class) ?? -1] ?? []}
            value={itemDbc.subclass}
            onChange={(v) => setItemDbc((prev) => ({ ...prev, subclass: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="Material"
          compact={compact}
          hint={
            <FieldHint
              description="物品材质分类标记，坐骑默认 4，无需修改"
              reference={getReference("dbc.item.material")}
              onApply={() => setItemDbc((prev) => ({ ...prev, material: 4 }))}
            />
          }
        >
          <OptionSelect
            options={MATERIAL_OPTIONS}
            value={itemDbc.material}
            onChange={(v) => setItemDbc((prev) => ({ ...prev, material: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="Inventory Type"
          compact={compact}
          hint={
            <FieldHint
              description="装备槽位类型，坐骑非装备物品固定为 0（Non-equippable）"
              reference={getReference("dbc.item.inventory_type")}
              onApply={() => setItemDbc((prev) => ({ ...prev, inventory_type: 0 }))}
            />
          }
        >
          <OptionSelect
            options={INVENTORY_TYPE_OPTIONS}
            value={itemDbc.inventory_type}
            onChange={(v) => setItemDbc((prev) => ({ ...prev, inventory_type: v }))}
            compact={compact}
          />
        </FormGroup>
      </div>
    </div>
  );
}
