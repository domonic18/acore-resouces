import { Plus, Trash2 } from "lucide-react";
import { SectionCard } from "@/features/resources/components/form/SectionCard";
import { FormGroup } from "@/features/resources/components/form/FormGroup";
import { FieldHint } from "@/features/resources/components/form/FieldHint";
import {
  ACQUISITION_CHANNEL_OPTIONS,
  createAcquisitionChannel,
} from "@/features/resources/lib/itemChannels";
import type { FormState } from "@/features/resources/hooks/useResourceForm";
import type { ResourceAcquisition } from "@/shared/types";
import { LootChannelFields } from "./acquisition/LootChannelFields";
import { QuestRewardChannelFields } from "./acquisition/QuestRewardChannelFields";
import { ScriptChannelFields } from "./acquisition/ScriptChannelFields";
import { VendorChannelFields } from "./acquisition/VendorChannelFields";

interface AcquisitionSectionProps {
  form: FormState;
  updateField: <K extends keyof FormState>(key: K, value: FormState[K]) => void;
  compact?: boolean;
}

function ChannelRow({
  channel,
  index,
  onReplace,
  onRemove,
  compact,
}: {
  channel: ResourceAcquisition;
  index: number;
  onReplace: (next: ResourceAcquisition) => void;
  onRemove: () => void;
  compact?: boolean;
}) {
  const option = ACQUISITION_CHANNEL_OPTIONS.find((o) => o.channel === channel.channel);

  return (
    <div className="rounded-md border border-border bg-bg-surface/50 p-3">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h4 className="text-xs font-semibold text-text-secondary">
          渠道 #{index + 1} · {option?.label ?? channel.channel}
        </h4>
        <button
          type="button"
          className="btn btn-ghost btn-sm text-danger"
          onClick={onRemove}
          title="删除该渠道"
        >
          <Trash2 className="h-3.5 w-3.5" />
          删除
        </button>
      </div>
      {channel.channel === "loot" && (
        <LootChannelFields
          channel={channel}
          onChange={(patch) => onReplace({ ...channel, ...patch })}
          compact={compact}
        />
      )}
      {channel.channel === "quest_reward" && (
        <QuestRewardChannelFields
          channel={channel}
          onChange={(patch) => onReplace({ ...channel, ...patch })}
          compact={compact}
        />
      )}
      {channel.channel === "vendor" && (
        <VendorChannelFields
          channel={channel}
          onChange={(patch) => onReplace({ ...channel, ...patch })}
          compact={compact}
        />
      )}
      {channel.channel === "script" && (
        <ScriptChannelFields
          channel={channel}
          onChange={(patch) => onReplace({ ...channel, ...patch })}
          compact={compact}
        />
      )}
    </div>
  );
}

/** 物品获取渠道：loot / quest_reward / vendor / script 列表与外部 SQL 归属。 */
export function AcquisitionSection({ form, updateField, compact }: AcquisitionSectionProps) {
  const replaceAt = (index: number, next: ResourceAcquisition) => {
    updateField(
      "acquisition",
      form.acquisition.map((ch, i) => (i === index ? next : ch)),
    );
  };
  const addChannel = (kind: ResourceAcquisition["channel"]) => {
    updateField("acquisition", [...form.acquisition, createAcquisitionChannel(kind)]);
  };

  return (
    <SectionCard title="获取渠道" compact={compact}>
      <div className="space-y-3">
        <FormGroup
          label="外部 SQL 归属（external_sql_owner）"
          compact={compact}
          hint={
            <FieldHint description="非空表示服务端 SQL 由外部模块维护（如 mod-challenge-modes），系统只管理元数据、不导出 SQL；留空由系统维护" />
          }
        >
          <input
            type="text"
            className={compact ? "form-input-compact" : "form-input"}
            value={form.external_sql_owner}
            onChange={(e) => updateField("external_sql_owner", e.target.value)}
            placeholder="例如 mod-challenge-modes"
          />
        </FormGroup>

        {form.acquisition.length === 0 && (
          <p className="text-xs text-text-tertiary">
            尚未配置获取渠道（无常驻挂点，如 GM 发放 / 脚本发放款）。
          </p>
        )}
        {form.acquisition.map((channel, index) => (
          <ChannelRow
            key={`${channel.channel}-${index}`}
            channel={channel}
            index={index}
            onReplace={(next) => replaceAt(index, next)}
            onRemove={() =>
              updateField(
                "acquisition",
                form.acquisition.filter((_, i) => i !== index),
              )
            }
            compact={compact}
          />
        ))}

        <div className="flex flex-wrap items-center gap-1.5">
          {ACQUISITION_CHANNEL_OPTIONS.map((opt) => (
            <button
              key={opt.channel}
              type="button"
              className="btn btn-sm"
              onClick={() => addChannel(opt.channel)}
            >
              <Plus className="h-3.5 w-3.5" />
              添加{opt.label}
            </button>
          ))}
        </div>
      </div>
    </SectionCard>
  );
}
