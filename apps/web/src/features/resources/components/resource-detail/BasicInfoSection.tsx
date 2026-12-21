import { SectionCard } from "@/features/resources/components/form/SectionCard";
import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { ResourceStageBadge } from "@/features/resources/components/badges/ResourceStatusBadge";
import { cn } from "@/shared/utils";
import { ExternalLink } from "lucide-react";
import { ADDED_STATUS_OPTIONS, DEBUG_STATUS_OPTIONS } from "@/shared/resourceStatus";
import type { AddedStatus, DebugStatus, Resource } from "@/shared/types";
import { SPECIAL_FEATURE_META } from "../../lib/specialFeatures";
import { PET_TYPES, NPC_TYPES, COSTUME_TYPES } from "../../lib/constants/resourceTypes";
import type { FormState } from "../../hooks/useResourceForm";

interface BasicInfoSectionProps {
  resource: Resource;
  form: FormState;
  updateField: <K extends keyof FormState>(key: K, value: FormState[K]) => void;
  compact?: boolean;
}

export function BasicInfoSection({ resource, form, updateField, compact }: BasicInfoSectionProps) {
  const inputCls = cn(compact ? "form-input-compact" : "form-input");
  const selectCls = cn(compact ? "form-select-compact" : "form-select");

  return (
    <SectionCard title="基础信息" compact={compact}>
      <div className={cn("form-grid", compact && "form-grid-compact")}>
        <FormGroup label="资源 ID" compact={compact}>
          <input type="text" className={inputCls} value={resource.id} readOnly />
        </FormGroup>
        <FormGroup label="模型文件夹" compact={compact}>
          <input
            type="text"
            className={inputCls}
            value={resource.model_folder ?? ""}
            placeholder={resource.resource_type === "costume" ? "原生 display 款无模型目录" : ""}
            readOnly
          />
        </FormGroup>
        <FormGroup label="官方名称" compact={compact}>
          <input
            type="text"
            className={inputCls}
            value={form.name}
            onChange={(e) => updateField("name", e.target.value)}
          />
          {(resource.official_db.spell_wowhead_url || resource.official_db.item_wowhead_url) && (
            <div className="mt-1 flex flex-wrap items-center gap-2">
              {resource.official_db.spell_wowhead_url && (
                <a
                  href={resource.official_db.spell_wowhead_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-[11px] text-accent hover:text-accent-hover"
                >
                  <ExternalLink className="h-3 w-3" /> Wowhead 法术页
                </a>
              )}
              {resource.official_db.item_wowhead_url && (
                <a
                  href={resource.official_db.item_wowhead_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-[11px] text-accent hover:text-accent-hover"
                >
                  <ExternalLink className="h-3 w-3" /> Wowhead 物品页
                </a>
              )}
              {resource.official_db.npc_wowhead_url && (
                <a
                  href={resource.official_db.npc_wowhead_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-[11px] text-accent hover:text-accent-hover"
                >
                  <ExternalLink className="h-3 w-3" /> Wowhead NPC 页
                </a>
              )}
            </div>
          )}
        </FormGroup>
        {resource.resource_type === "mount" && (
          <>
            <FormGroup label="坐骑类型" compact={compact}>
              <select
                className={selectCls}
                value={form.mount_type}
                onChange={(e) => updateField("mount_type", e.target.value)}
              >
                <option value="">未设置</option>
                <option>飞行坐骑</option>
                <option>陆地坐骑</option>
                <option>水域坐骑</option>
              </select>
            </FormGroup>
            <FormGroup label="星级" compact={compact}>
              <select
                className={selectCls}
                value={form.star_rating}
                onChange={(e) => updateField("star_rating", e.target.value)}
              >
                <option value="">未设置</option>
                <option>一星</option>
                <option>二星</option>
                <option>三星</option>
                <option>四星</option>
                <option>五星</option>
              </select>
            </FormGroup>
            <FormGroup label="子类型" compact={compact}>
              <input
                type="text"
                className={inputCls}
                value={form.subtype}
                onChange={(e) => updateField("subtype", e.target.value)}
              />
            </FormGroup>
            <FormGroup label="特殊功能" compact={compact}>
              <div className="space-y-1.5 py-1">
                {SPECIAL_FEATURE_META.map((meta) => (
                  <label
                    key={meta.value}
                    className="flex cursor-pointer items-start gap-1.5 text-xs text-text-secondary"
                  >
                    <input
                      type="checkbox"
                      className="mt-0.5 h-3.5 w-3.5 shrink-0 accent-blue-500"
                      checked={form.special_features.includes(meta.value)}
                      onChange={(e) =>
                        updateField(
                          "special_features",
                          e.target.checked
                            ? [...form.special_features, meta.value]
                            : form.special_features.filter((f) => f !== meta.value),
                        )
                      }
                    />
                    <span className="min-w-0">
                      <span className="flex flex-wrap items-center gap-1.5">
                        <span className="text-text-primary">{meta.value}</span>
                        {meta.requiresVehicle && (
                          <span className="badge badge-warning">需配置载具</span>
                        )}
                      </span>
                      <span className="mt-0.5 block text-[11px] leading-4 text-text-tertiary">
                        {meta.description}
                      </span>
                    </span>
                  </label>
                ))}
              </div>
            </FormGroup>
          </>
        )}
        {resource.resource_type === "costume" && (
          <FormGroup label="变装分类" compact={compact}>
            <select
              className={selectCls}
              value={form.costume_type}
              onChange={(e) => updateField("costume_type", e.target.value)}
            >
              <option value="">未设置</option>
              {COSTUME_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </FormGroup>
        )}
        {resource.resource_type !== "mount" && resource.resource_type !== "costume" && (
          <>
            {resource.resource_type === "pet" && (
              <>
                <FormGroup label="宠物分类" compact={compact}>
                  <select
                    className={selectCls}
                    value={form.pet_type}
                    onChange={(e) => updateField("pet_type", e.target.value)}
                  >
                    <option value="">未设置</option>
                    {PET_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </FormGroup>
                <FormGroup label="细分" compact={compact}>
                  <input
                    type="text"
                    className={inputCls}
                    value={form.subtype}
                    onChange={(e) => updateField("subtype", e.target.value)}
                  />
                </FormGroup>
              </>
            )}
            {resource.resource_type === "npc" && (
              <>
                <FormGroup label="生物类型" compact={compact}>
                  <select
                    className={selectCls}
                    value={form.npc_type}
                    onChange={(e) => updateField("npc_type", e.target.value)}
                  >
                    <option value="">未设置</option>
                    {NPC_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </FormGroup>
                <FormGroup label="细分" compact={compact}>
                  <input
                    type="text"
                    className={inputCls}
                    value={form.subtype}
                    onChange={(e) => updateField("subtype", e.target.value)}
                  />
                </FormGroup>
              </>
            )}
            <FormGroup label="稀有度" compact={compact}>
              <input
                type="text"
                className={inputCls}
                value={form.rarity}
                onChange={(e) => updateField("rarity", e.target.value)}
              />
            </FormGroup>
          </>
        )}
        <FormGroup label="状态" compact={compact}>
          <div className="flex h-[34px] items-center gap-3">
            <select
              className={selectCls}
              value={form.debug_status}
              onChange={(e) => updateField("debug_status", e.target.value as DebugStatus)}
              title="客户端实测状态"
            >
              {DEBUG_STATUS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            <select
              className={selectCls}
              value={form.added_status}
              onChange={(e) => updateField("added_status", e.target.value as AddedStatus)}
              title="补丁添加状态"
            >
              {ADDED_STATUS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            <ResourceStageBadge resource={resource} />
          </div>
        </FormGroup>
      </div>
    </SectionCard>
  );
}
