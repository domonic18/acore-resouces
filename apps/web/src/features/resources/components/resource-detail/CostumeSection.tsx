import { SectionCard } from "@/features/resources/components/form/SectionCard";
import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import { cn } from "@/shared/utils";
import type { FormState } from "../../hooks/useResourceForm";

interface CostumeSectionProps {
  form: FormState;
  updateField: <K extends keyof FormState>(key: K, value: FormState[K]) => void;
  compact?: boolean;
}

/** 变装参数（CostumeParams）：落 world 库 costume 表，时长 / 冷却单位为秒。 */
export function CostumeSection({ form, updateField, compact }: CostumeSectionProps) {
  return (
    <SectionCard title="变装参数" compact={compact}>
      <div className={cn("form-grid", compact && "form-grid-compact")}>
        <FormGroup
          label="形态 Display ID"
          hint={
            <FieldHint description="变身后外观的 CreatureDisplayInfo.ID：原生款填客户端自带 CDI（如 16174），自定义模型款填 160000+资源ID" />
          }
        >
          <input
            type="number"
            className="form-input"
            value={form.costume_display_id}
            onChange={(e) => updateField("costume_display_id", e.target.value)}
          />
        </FormGroup>
        <FormGroup
          label="音效 Sound ID"
          hint={<FieldHint description="变身后替换的音效声 ID，0 表示不替换" />}
        >
          <input
            type="number"
            className="form-input"
            value={form.costume_sound_id}
            onChange={(e) => updateField("costume_sound_id", e.target.value)}
          />
        </FormGroup>
        <FormGroup
          label="体型缩放"
          hint={<FieldHint description="变身后模型缩放倍率，1.0 为原始体型" />}
        >
          <input
            type="number"
            step="0.05"
            className="form-input"
            value={form.costume_scale}
            onChange={(e) => updateField("costume_scale", e.target.value)}
          />
        </FormGroup>
        <FormGroup
          label="时长（秒）"
          hint={
            <FieldHint description="每次变装的持续时间（秒）；-1 表示回落模块 conf 配置（缺省 3600）" />
          }
        >
          <input
            type="number"
            className="form-input"
            value={form.costume_duration}
            onChange={(e) => updateField("costume_duration", e.target.value)}
          />
        </FormGroup>
        <FormGroup
          label="冷却（秒）"
          hint={
            <FieldHint description="重复使用的冷却时间（秒）；-1 表示回落模块 conf 配置（缺省 30）" />
          }
        >
          <input
            type="number"
            className="form-input"
            value={form.costume_cooldown}
            onChange={(e) => updateField("costume_cooldown", e.target.value)}
          />
        </FormGroup>
      </div>
    </SectionCard>
  );
}
