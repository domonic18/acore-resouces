import { useMemo, useState } from "react";
import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { NumberInput } from "@/features/resources/components/form/NumberInput";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { useFieldReference } from "@/features/resources/hooks/useFieldReference";
import { useLinkedFieldValue } from "@/features/resources/hooks/useLinkedFieldValue";
import type { ResourceFormState } from "@/features/resources/hooks/useResourceForm";
import { cn } from "@/shared/utils";
import { LinkedIdField } from "../LinkedIdField";
import type { Resource } from "@/shared/types";

interface SpellDbcFieldsProps {
  form: ResourceFormState;
  resourceType: Resource["resource_type"];
  movementType: string;
  compact?: boolean;
}

export function SpellDbcFields({ form, resourceType, movementType, compact }: SpellDbcFieldsProps) {
  const getReference = useFieldReference(resourceType);
  const iconRefValue = getReference("dbc.spell.icon_id")?.value ?? null;
  const speedRefValue = getReference("dbc.spell.speed")?.value ?? null;
  const flightSpeedRefValue = getReference("dbc.spell.flight_speed")?.value ?? null;
  const swimSpeedRefValue = getReference("dbc.spell.swim_speed")?.value ?? null;

  const isFlying = movementType === "飞行坐骑";
  const isWater = movementType === "水域坐骑";

  const { spellDbc, setSpellDbc, spellDb } = form;
  const [visualIdLocked, setVisualIdLocked] = useState(true);

  const liveCreatureEntry = useMemo(() => {
    const raw = spellDb.entry;
    const n = Number(raw);
    return raw !== null && raw !== undefined && raw !== "" && !Number.isNaN(n) ? n : null;
  }, [spellDb]);

  useLinkedFieldValue(visualIdLocked, liveCreatureEntry, "visual_id", setSpellDbc);

  return (
    <div className="rounded-md border border-border bg-bg-surface/50 p-3">
      <h4 className="mb-2 text-xs font-semibold text-text-secondary">Spell DBC</h4>
      <div className="grid gap-2 sm:grid-cols-2">
        <FormGroup
          label="Name"
          compact={compact}
          hint={<FieldHint description="法术名称，客户端中显示；建议与基础信息中的官方译名一致" />}
        >
          <input
            type="text"
            className={cn(compact ? "form-input-compact" : "form-input")}
            value={String(spellDbc.name ?? "")}
            onChange={(e) =>
              setSpellDbc((prev) => ({
                ...prev,
                name: e.target.value,
              }))
            }
          />
        </FormGroup>
        <FormGroup
          label="Icon ID"
          compact={compact}
          hint={
            <FieldHint
              description="法术图标在 SpellIcon.dbc 中的记录 ID，需要 icon_name → icon_id 映射；暂无可靠自动映射，可参考已添加坐骑的常见值"
              reference={getReference("dbc.spell.icon_id")}
              onApply={
                iconRefValue !== null
                  ? () =>
                      setSpellDbc((prev) => ({
                        ...prev,
                        icon_id: Number(iconRefValue),
                      }))
                  : undefined
              }
            />
          }
        >
          <NumberInput
            value={spellDbc.icon_id}
            onChange={(v) => setSpellDbc((prev) => ({ ...prev, icon_id: v }))}
            compact={compact}
          />
        </FormGroup>
        <FormGroup
          label="Visual ID"
          compact={compact}
          hint={
            <FieldHint description="挂骑生物的 creature entry（自定义段 9140000+资源ID），默认自动跟随下方生物 entry（creature_template.entry），解锁后可手动覆盖" />
          }
        >
          <LinkedIdField
            value={visualIdLocked ? liveCreatureEntry : spellDbc.visual_id}
            linkedLabel="生物 entry → creature_template.entry"
            locked={visualIdLocked}
            onToggleLock={() => setVisualIdLocked((prev) => !prev)}
            onChange={(v) => setSpellDbc((prev) => ({ ...prev, visual_id: v }))}
            compact={compact}
          />
        </FormGroup>

        {!isWater && (
          <FormGroup
            label="陆地移动速度 (%)"
            compact={compact}
            hint={
              <FieldHint
                description="地面移动速度百分比（100 为默认跑速），对应移动速度光环 EffectBasePoints；飞行坐骑陆上行走也用此值。留空使用模板默认 100"
                reference={getReference("dbc.spell.speed")}
                onApply={
                  speedRefValue !== null
                    ? () =>
                        setSpellDbc((prev) => ({
                          ...prev,
                          speed: Number(speedRefValue),
                        }))
                    : undefined
                }
              />
            }
          >
            <NumberInput
              value={spellDbc.speed}
              onChange={(v) => setSpellDbc((prev) => ({ ...prev, speed: v }))}
              compact={compact}
            />
          </FormGroup>
        )}

        {isFlying && (
          <FormGroup
            label="飞行移动速度 (%)"
            compact={compact}
            hint={
              <FieldHint
                description="飞行状态移动速度百分比，官方档位 280/310。留空默认 280"
                reference={getReference("dbc.spell.flight_speed")}
                onApply={
                  flightSpeedRefValue !== null
                    ? () =>
                        setSpellDbc((prev) => ({
                          ...prev,
                          flight_speed: Number(flightSpeedRefValue),
                        }))
                    : undefined
                }
              />
            }
          >
            <NumberInput
              value={spellDbc.flight_speed}
              onChange={(v) => setSpellDbc((prev) => ({ ...prev, flight_speed: v }))}
              compact={compact}
            />
          </FormGroup>
        )}

        {isWater && (
          <FormGroup
            label="游泳移动速度 (%)"
            compact={compact}
            hint={
              <FieldHint
                description="游泳速度百分比（模板默认 60），仅在水中生效"
                reference={getReference("dbc.spell.swim_speed")}
                onApply={
                  swimSpeedRefValue !== null
                    ? () =>
                        setSpellDbc((prev) => ({
                          ...prev,
                          swim_speed: Number(swimSpeedRefValue),
                        }))
                    : undefined
                }
              />
            }
          >
            <NumberInput
              value={spellDbc.swim_speed}
              onChange={(v) => setSpellDbc((prev) => ({ ...prev, swim_speed: v }))}
              compact={compact}
            />
          </FormGroup>
        )}

        <FormGroup
          label="法术描述"
          compact={compact}
          className="sm:col-span-2"
          hint={
            <FieldHint description="游戏内法术悬停提示文本，导出写入 Description_Lang；留空时按坐骑类型自动生成（如「召唤或解散一只可供骑乘的XX。只能在外域或诺森德召唤这种坐骑。」）" />
          }
        >
          <textarea
            rows={2}
            className="form-textarea"
            value={String(spellDbc.description ?? "")}
            onChange={(e) =>
              setSpellDbc((prev) => ({
                ...prev,
                description: e.target.value,
              }))
            }
          />
        </FormGroup>
      </div>
    </div>
  );
}
