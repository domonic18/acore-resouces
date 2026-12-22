import type { ResourceAcquisition, ResourceLootContent } from "@/shared/types";

export type AcquisitionChannelKind = ResourceAcquisition["channel"];

export const ACQUISITION_CHANNEL_OPTIONS: {
  channel: AcquisitionChannelKind;
  label: string;
}[] = [
  { channel: "loot", label: "掉落" },
  { channel: "quest_reward", label: "任务奖励" },
  { channel: "vendor", label: "商人货架" },
  { channel: "script", label: "脚本发放" },
];

/** 新增渠道条目：缺省值按后端 schema 默认口径，数值字段置 0 由用户填写。 */
export function createAcquisitionChannel(channel: AcquisitionChannelKind): ResourceAcquisition {
  switch (channel) {
    case "loot":
      return {
        channel: "loot",
        source: "creature",
        entry: 0,
        instance: null,
        boss: null,
        rate: 0,
        min_count: 1,
        max_count: 1,
        loot_mode: 1,
      };
    case "quest_reward":
      return {
        channel: "quest_reward",
        quest_id: 0,
        slot: 1,
        count: 1,
        detach: false,
        note: null,
      };
    case "vendor":
      return {
        channel: "vendor",
        npc_entry: 0,
        extended_cost: 0,
        maxcount: 0,
        incrtime: 0,
      };
    case "script":
      return { channel: "script", module: "", note: null };
  }
}

export function createLootContent(): ResourceLootContent {
  return { item: 0, chance: 100, min_count: 1, max_count: 1, group_id: 0, loot_mode: 1 };
}

/** YAML 掉率小数（0.03）→ 界面百分比（3） */
export function rateToPercent(rate: number): number {
  return Number((rate * 100).toFixed(4));
}

/** 界面百分比（3）→ YAML 掉率小数（0.03）；清空按 0 处理 */
export function percentToRate(percent: number | null): number {
  return percent === null ? 0 : Number((percent / 100).toFixed(10));
}
