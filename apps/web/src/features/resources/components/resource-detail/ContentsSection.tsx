import { Plus, Trash2 } from "lucide-react";
import { SectionCard } from "@/features/resources/components/form/SectionCard";
import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { NumberInput } from "@/features/resources/components/form/NumberInput";
import { createLootContent } from "@/features/resources/lib/itemChannels";
import { normalizeInt } from "@/features/resources/lib/detailHelpers";
import type { FormState } from "@/features/resources/hooks/useResourceForm";
import type { ResourceLootContent } from "@/shared/types";

interface ContentsSectionProps {
  form: FormState;
  updateField: <K extends keyof FormState>(key: K, value: FormState[K]) => void;
  compact?: boolean;
}

/** 容器内容物（item_loot_template 行）：开包产出的物品、几率与数量。 */
export function ContentsSection({ form, updateField, compact }: ContentsSectionProps) {
  const replaceAt = (index: number, next: ResourceLootContent) => {
    updateField(
      "contents",
      form.contents.map((c, i) => (i === index ? next : c)),
    );
  };

  return (
    <SectionCard title="内容物" compact={compact}>
      <div className="space-y-3">
        {form.contents.length === 0 && (
          <p className="text-xs text-text-tertiary">
            非容器物品留空；容器物品在此声明开包产出内容。
          </p>
        )}
        {form.contents.map((content, index) => (
          <div key={index} className="rounded-md border border-border bg-bg-surface/50 p-3">
            <div className="mb-2 flex items-center justify-between gap-2">
              <h4 className="text-xs font-semibold text-text-secondary">内容物 #{index + 1}</h4>
              <button
                type="button"
                className="btn btn-ghost btn-sm text-danger"
                onClick={() =>
                  updateField(
                    "contents",
                    form.contents.filter((_, i) => i !== index),
                  )
                }
                title="删除该内容物"
              >
                <Trash2 className="h-3.5 w-3.5" />
                删除
              </button>
            </div>
            <div className="grid gap-2 sm:grid-cols-3">
              <FormGroup
                label="Item entry"
                compact={compact}
                hint={<FieldHint description="开包产出的物品 entry（Item.dbc ID）" />}
              >
                <NumberInput
                  value={content.item}
                  onChange={(v) => replaceAt(index, { ...content, item: normalizeInt(v) ?? 0 })}
                  compact={compact}
                />
              </FormGroup>
              <FormGroup
                label="几率 (%)"
                compact={compact}
                hint={<FieldHint description="0–100 的百分比（Chance 字段），100 = 必出" />}
              >
                <NumberInput
                  value={content.chance}
                  onChange={(v) => replaceAt(index, { ...content, chance: v ?? 0 })}
                  compact={compact}
                />
              </FormGroup>
              <div className="grid grid-cols-2 gap-2">
                <FormGroup label="最少" compact={compact}>
                  <NumberInput
                    value={content.min_count}
                    onChange={(v) =>
                      replaceAt(index, { ...content, min_count: normalizeInt(v) ?? 1 })
                    }
                    compact={compact}
                  />
                </FormGroup>
                <FormGroup label="最多" compact={compact}>
                  <NumberInput
                    value={content.max_count}
                    onChange={(v) =>
                      replaceAt(index, { ...content, max_count: normalizeInt(v) ?? 1 })
                    }
                    compact={compact}
                  />
                </FormGroup>
              </div>
              <div className="grid grid-cols-3 gap-2 sm:col-span-3">
                <FormGroup label="分组 GroupId" compact={compact}>
                  <NumberInput
                    value={content.group_id}
                    onChange={(v) =>
                      replaceAt(index, { ...content, group_id: normalizeInt(v) ?? 0 })
                    }
                    compact={compact}
                  />
                </FormGroup>
                <FormGroup label="LootMode" compact={compact}>
                  <NumberInput
                    value={content.loot_mode}
                    onChange={(v) =>
                      replaceAt(index, { ...content, loot_mode: normalizeInt(v) ?? 1 })
                    }
                    compact={compact}
                  />
                </FormGroup>
              </div>
            </div>
          </div>
        ))}

        <button
          type="button"
          className="btn btn-sm"
          onClick={() => updateField("contents", [...form.contents, createLootContent()])}
        >
          <Plus className="h-3.5 w-3.5" />
          添加内容物
        </button>
      </div>
    </SectionCard>
  );
}
