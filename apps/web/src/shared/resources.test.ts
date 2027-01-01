import { describe, expect, it } from "vitest";
import { getWowdbEntryUrl } from "./resources";

describe("getWowdbEntryUrl", () => {
  it("creature → /npc/{entry}，gameobject → /object/{entry}", () => {
    expect(getWowdbEntryUrl("https://db.example.com", "creature", 15990)).toBe(
      "https://db.example.com/npc/15990",
    );
    expect(getWowdbEntryUrl("https://db.example.com", "gameobject", 181246)).toBe(
      "https://db.example.com/object/181246",
    );
  });

  it("未配置站点、无 entry 或 entry ≤ 0 时不出链接", () => {
    expect(getWowdbEntryUrl(null, "creature", 15990)).toBeNull();
    expect(getWowdbEntryUrl("", "creature", 15990)).toBeNull();
    expect(getWowdbEntryUrl(undefined, "creature", 15990)).toBeNull();
    expect(getWowdbEntryUrl("https://db.example.com", "creature", null)).toBeNull();
    expect(getWowdbEntryUrl("https://db.example.com", "creature", undefined)).toBeNull();
    expect(getWowdbEntryUrl("https://db.example.com", "creature", 0)).toBeNull();
  });
});
