import { describe, expect, it } from "vitest";
import {
  ACQUISITION_CHANNEL_OPTIONS,
  createAcquisitionChannel,
  createLootContent,
  percentToRate,
  rateToPercent,
} from "./itemChannels";

describe("itemChannels", () => {
  it("creates a default entry for every channel option", () => {
    for (const opt of ACQUISITION_CHANNEL_OPTIONS) {
      expect(createAcquisitionChannel(opt.channel).channel).toBe(opt.channel);
    }
  });

  it("creates quest_reward channel with detach off and slot 1", () => {
    expect(createAcquisitionChannel("quest_reward")).toEqual({
      channel: "quest_reward",
      quest_id: 0,
      slot: 1,
      count: 1,
      detach: false,
      note: null,
    });
  });

  it("creates a full-chance (100) loot content entry", () => {
    const content = createLootContent();
    expect(content.chance).toBe(100);
    expect(content.min_count).toBe(1);
    expect(content.max_count).toBe(1);
    expect(content.group_id).toBe(0);
    expect(content.loot_mode).toBe(1);
  });

  it("converts loot rate between YAML decimal and UI percent without float drift", () => {
    expect(rateToPercent(0.03)).toBe(3);
    expect(rateToPercent(0.001)).toBe(0.1);
    expect(percentToRate(3)).toBe(0.03);
    expect(percentToRate(null)).toBe(0);
    expect(percentToRate(rateToPercent(0.035))).toBe(0.035);
  });
});
