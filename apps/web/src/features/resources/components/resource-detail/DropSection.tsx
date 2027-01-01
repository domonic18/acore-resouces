import { SectionCard } from "@/features/resources/components/form/SectionCard";
import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { DropSourceLink } from "@/features/resources/components/DropSourceLink";
import { normalizeInt } from "@/features/resources/lib/detailHelpers";
import { formatDropSpot } from "@/features/resources/lib/dropFormat";
import { cn } from "@/shared/utils";
import type { Resource } from "@/shared/types";
import type { FormState } from "../../hooks/useResourceForm";

interface DropSectionProps {
  resource: Resource;
  form: FormState;
  updateField: <K extends keyof FormState>(key: K, value: FormState[K]) => void;
  compact?: boolean;
}

/** 掉落挂点（loot 表的 Entry 侧）：creature / gameobject entry、副本、Boss 与掉率。 */
export function DropSection({ resource, form, updateField, compact }: DropSectionProps) {
  // 链接跟表单实时值走（entry 改动未保存也能点开 wowdb 核对）；来源类型无编辑入口，取已保存值
  const liveEntry = normalizeInt(form.drop_entry);
  const liveBoss = typeof form.drop_boss === "string" ? form.drop_boss.trim() : "";

  return (
    <SectionCard title="掉落信息" compact={compact}>
      <div className={cn("form-grid", compact && "form-grid-compact")}>
        <FormGroup
          label="掉落 entry"
          hint={
            <FieldHint description="掉落源的 creature 或 gameobject entry，留空/0 表示该坐骑不可通过掉落获取" />
          }
        >
          <input
            type="number"
            className="form-input"
            value={form.drop_entry}
            onChange={(e) => updateField("drop_entry", e.target.value)}
          />
        </FormGroup>
        <FormGroup
          label="副本"
          hint={<FieldHint description="掉落所在副本或区域名称，便于检索筛选" />}
        >
          <input
            type="text"
            className="form-input"
            value={form.drop_instance}
            onChange={(e) => updateField("drop_instance", e.target.value)}
          />
        </FormGroup>
        <FormGroup label="Boss 名称" hint={<FieldHint description="掉落该坐骑的 Boss 名称" />}>
          <input
            type="text"
            className="form-input"
            value={form.drop_boss}
            onChange={(e) => updateField("drop_boss", e.target.value)}
          />
          {liveEntry !== null && liveEntry > 0 && (
            <div className="mt-1">
              <DropSourceLink
                source={resource.drop.source}
                entry={liveEntry}
                label={`${liveBoss || "掉落来源"} (#${liveEntry})`}
                className="inline-flex items-center text-[11px] text-accent hover:text-accent-hover"
              />
            </div>
          )}
        </FormGroup>
        <FormGroup
          label="掉率 (%)"
          hint={
            <FieldHint description="百分比数值，如 1 表示 1% 掉率；保存时自动转为 YAML 小数（0.01），导出时写入 loot 表 Chance 字段" />
          }
        >
          <input
            type="number"
            step="0.1"
            min="0"
            max="100"
            className="form-input"
            value={form.drop_rate}
            onChange={(e) => updateField("drop_rate", e.target.value)}
          />
        </FormGroup>
      </div>
      {resource.drop.additional.length > 0 && (
        <div className="mt-3 space-y-1">
          <p className="text-[11px] text-text-tertiary">
            追加挂点（additional，同 Boss 其他难度 entry，仅 YAML 维护）
          </p>
          {resource.drop.additional.map((spot, index) => (
            <div
              key={`${spot.entry ?? 0}-${index}`}
              className="flex flex-wrap items-center gap-1 text-[11px] text-text-secondary"
            >
              <span>{formatDropSpot(spot) || "（未填副本/Boss）"}</span>
              {spot.rate !== null && <span>· {Math.round(spot.rate * 10000) / 100}%</span>}
              {spot.entry !== null && spot.entry > 0 && (
                <DropSourceLink
                  source={spot.source}
                  entry={spot.entry}
                  label="wowdb"
                  className="inline-flex items-center text-accent hover:text-accent-hover"
                />
              )}
            </div>
          ))}
        </div>
      )}
    </SectionCard>
  );
}
