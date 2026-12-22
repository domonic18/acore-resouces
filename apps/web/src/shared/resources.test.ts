import { describe, expect, it } from "vitest";
import { getWowdbEntryUrl } from "./resources";

describe("getWowdbEntryUrl", () => {
  it("creature → /npc/{entry}，gameobject → /object/{entry}", () => {
    expect(getWowdbEntryUrl("https://db.lokta.cn", "creature", 15990)).toBe(
      "https://db.lokta.cn/npc/15990",
    );
    expect(getWowdbEntryUrl("https://db.lokta.cn", "gameobject", 181246)).toBe(
      "https://db.lokta.cn/object/181246",
    );
  });

  it("未配置站点、无 entry 或 entry ≤ 0 时不出链接", () => {
    expect(getWowdbEntryUrl(null, "creature", 15990)).toBeNull();
    expect(getWowdbEntryUrl("", "creature", 15990)).toBeNull();
    expect(getWowdbEntryUrl(undefined, "creature", 15990)).toBeNull();
    expect(getWowdbEntryUrl("https://db.lokta.cn", "creature", null)).toBeNull();
    expect(getWowdbEntryUrl("https://db.lokta.cn", "creature", undefined)).toBeNull();
    expect(getWowdbEntryUrl("https://db.lokta.cn", "creature", 0)).toBeNull();
  });
});
