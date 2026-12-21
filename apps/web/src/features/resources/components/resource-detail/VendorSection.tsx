import { SectionCard } from "@/features/resources/components/form/SectionCard";
import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { cn } from "@/shared/utils";
import type { Resource } from "@/shared/types";
import type { FormState } from "../../hooks/useResourceForm";

interface VendorSectionProps {
  resource: Resource;
  form: FormState;
  updateField: <K extends keyof FormState>(key: K, value: FormState[K]) => void;
  compact?: boolean;
}

/** 商人货架（npc_vendor 行）：NPC entry + 商栈币档位 extended_cost。 */
export function VendorSection({ resource, form, updateField, compact }: VendorSectionProps) {
  const hasVendor = resource.resource_type === "costume" && resource.vendor !== null;

  return (
    <SectionCard title="商人信息" compact={compact}>
      <div className="space-y-3">
        {!hasVendor && (
          <p className="text-xs text-text-tertiary">
            尚未配置商人货架；填写商人 NPC entry
            保存后即新建（留空不变更，且无法通过本页清除已有货架）。
          </p>
        )}
        <div className={cn("form-grid", compact && "form-grid-compact")}>
          <FormGroup
            label="商人 NPC Entry"
            hint={<FieldHint description="出售该变装的商人 NPC entry（如 32216）；留空不修改" />}
          >
            <input
              type="number"
              className="form-input"
              value={form.vendor_npc_entry}
              onChange={(e) => updateField("vendor_npc_entry", e.target.value)}
            />
          </FormGroup>
          <FormGroup
            label="商栈币档位 Extended Cost"
            hint={
              <FieldHint description="ItemExtendedCost.dbc 的 id；0 或留空 = 金币直售（价格取 item_template.BuyPrice），商栈币档位如 20003 = ×150" />
            }
          >
            <input
              type="number"
              className="form-input"
              value={form.vendor_extended_cost}
              onChange={(e) => updateField("vendor_extended_cost", e.target.value)}
            />
          </FormGroup>
        </div>
      </div>
    </SectionCard>
  );
}
