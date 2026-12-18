import { useState } from "react";
import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { OptionSelect } from "@/features/resources/components/form/OptionSelect";
import { useLinkedFieldValue } from "@/features/resources/hooks/useLinkedFieldValue";
import type { ResourceFormState } from "@/features/resources/hooks/useResourceForm";
import { cn } from "@/shared/utils";
import { IdOriginBadge } from "../IdOriginBadge";
import { LinkedIdField } from "../LinkedIdField";
import { QUALITY_OPTIONS, BONDING_OPTIONS } from "@/features/resources/lib/constants/itemOptions";
import { isRequiredEmpty, REQUIRED_FIELD_HINT } from "@/features/resources/requiredFields";

interface DbFieldsProps {
  form: ResourceFormState;
  /** 官方法术页链接，spellid_2 官方判定依据 */
  spellWowheadUrl: string;
  /** 实时法术 ID（跟随编辑中的 dbc.spell.id），用于 spellid_2 自动跟随 */
  linkedSpellId: number | null;
  onNavigateToLinkedSection?: () => void;
  compact?: boolean;
}

export function DbFields({
  form,
  spellWowheadUrl,
  linkedSpellId,
  onNavigateToLinkedSection,
  compact,
}: DbFieldsProps) {
  const { itemDb, setItemDb } = form;
  const [spellIdLocked, setSpellIdLocked] = useState(true);

  useLinkedFieldValue(spellIdLocked, linkedSpellId, "spellid_2", setItemDb);

  const nameInvalid = isRequiredEmpty(itemDb.name);

  return (
    <div className="rounded-md border border-border bg-bg-surface/50 p-3">
      <h4 className="mb-2 text-xs font-semibold text-text-secondary">
        Item 数据库（item_template）
      </h4>
      <div className="grid gap-2 sm:grid-cols-2">
        <FormGroup
          label="name"
          compact={compact}
          hint={<FieldHint description="数据库侧物品名称，建议与官方译名一致" />}
          error={nameInvalid ? REQUIRED_FIELD_HINT : undefined}
        >
          <input
            type="text"
            className={cn(
              compact ? "form-input-compact" : "form-input",
              nameInvalid && "form-input-invalid",
            )}
            aria-invalid={nameInvalid || undefined}
            value={String(itemDb.name ?? "")}
            onChange={(e) => setItemDb((prev) => ({ ...prev, name: e.target.value }))}
          />
        </FormGroup>
        <FormGroup
          label="Quality 品质"
          compact={compact}
          hint={
            <FieldHint description="品质颜色：0 灰 1 白 2 绿 3 蓝 4 紫 5 橙，坐骑默认 4（紫色）" />
          }
        >
          <OptionSelect
            options={QUALITY_OPTIONS}
            value={itemDb.Quality}
            onChange={(v) => setItemDb((prev) => ({ ...prev, Quality: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="bonding 绑定"
          compact={compact}
          hint={
            <FieldHint description="绑定类型：不绑定 / 拾取绑定（BoP）/ 装备绑定（BoE）/ 使用绑定（BoU），坐骑默认 1（拾取绑定）" />
          }
        >
          <OptionSelect
            options={BONDING_OPTIONS}
            value={itemDb.bonding}
            onChange={(v) => setItemDb((prev) => ({ ...prev, bonding: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label={
            <>
              spellid_2{" "}
              <IdOriginBadge value={linkedSpellId} type="spell" wowheadUrl={spellWowheadUrl} />
            </>
          }
          compact={compact}
          hint={
            <FieldHint description="右键使用物品时触发的法术 ID，默认自动跟随技能信息中的法术 ID（DBC ID），解锁后可手动覆盖" />
          }
        >
          <LinkedIdField
            value={spellIdLocked ? linkedSpellId : itemDb.spellid_2}
            linkedLabel="技能 ID → dbc.spell.id"
            locked={spellIdLocked}
            onToggleLock={() => setSpellIdLocked((prev) => !prev)}
            onNavigate={onNavigateToLinkedSection}
            onChange={(v) => setItemDb((prev) => ({ ...prev, spellid_2: v }))}
            compact={compact}
          />
        </FormGroup>
      </div>
    </div>
  );
}
