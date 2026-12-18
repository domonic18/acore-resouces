import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { NumberInput } from "@/features/resources/components/form/NumberInput";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import type { ResourceFormState } from "@/features/resources/hooks/useResourceForm";
import { cn } from "@/shared/utils";

interface ItemStatsFieldsProps {
  form: ResourceFormState;
  compact?: boolean;
}

export function ItemStatsFields({ form, compact }: ItemStatsFieldsProps) {
  const { itemDb, setItemDb } = form;

  return (
    <div className="rounded-md border border-border bg-bg-surface/50 p-3">
      <h4 className="mb-2 text-xs font-semibold text-text-secondary">等级 / 堆叠 / 价格</h4>
      <div className="grid gap-2 sm:grid-cols-3">
        <FormGroup
          label="ItemLevel"
          compact={compact}
          hint={<FieldHint description="物品等级，影响物品颜色框与参考属性，坐骑默认 40" />}
        >
          <NumberInput
            value={itemDb.ItemLevel}
            onChange={(v) => setItemDb((prev) => ({ ...prev, ItemLevel: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="stackable"
          compact={compact}
          hint={<FieldHint description="最大堆叠数量，1 为不可堆叠" />}
        >
          <NumberInput
            value={itemDb.stackable}
            onChange={(v) => setItemDb((prev) => ({ ...prev, stackable: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="BuyCount"
          compact={compact}
          hint={<FieldHint description="商人出售时一次购买的个数，默认 1" />}
        >
          <NumberInput
            value={itemDb.BuyCount}
            onChange={(v) => setItemDb((prev) => ({ ...prev, BuyCount: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="BuyPrice"
          compact={compact}
          hint={
            <FieldHint description="购买价格，单位铜（1金=10000铜，1银=100铜），坐骑默认 100 金" />
          }
        >
          <NumberInput
            value={itemDb.BuyPrice}
            onChange={(v) => setItemDb((prev) => ({ ...prev, BuyPrice: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="SellPrice"
          compact={compact}
          hint={
            <FieldHint description="卖给商人价格，单位铜（1金=10000铜，1银=100铜），坐骑默认 25 金" />
          }
        >
          <NumberInput
            value={itemDb.SellPrice}
            onChange={(v) => setItemDb((prev) => ({ ...prev, SellPrice: v }))}
            compact={compact}
          />
        </FormGroup>
      </div>
      <FormGroup
        label="description"
        compact={compact}
        hint={<FieldHint description="物品鼠标悬停描述文本，坐骑默认「教你学会召唤这种坐骑…」" />}
      >
        <input
          type="text"
          className={cn(compact ? "form-input-compact" : "form-input")}
          value={String(itemDb.description ?? "")}
          onChange={(e) => setItemDb((prev) => ({ ...prev, description: e.target.value }))}
        />
      </FormGroup>
    </div>
  );
}
