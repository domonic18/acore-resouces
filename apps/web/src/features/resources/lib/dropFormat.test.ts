import { describe, expect, it } from "vitest";
import { formatDrop, formatDropSpot } from "./dropFormat";

type DropSpot = {
  source: "creature";
  entry: number | null;
  instance: string | null;
  boss: string | null;
  rate: number | null;
  set_lootid: boolean;
};

describe("掉落文案格式化", () => {
  const drop = (instance: string | null, boss: string | null, entry: number | null = null) => ({
    source: "creature" as const,
    entry,
    instance,
    boss,
    rate: null,
    set_lootid: false,
    additional: [] as DropSpot[],
  });

  it("拼接副本与 Boss，缺省回落破折号", () => {
    expect(formatDrop(drop("纳克萨玛斯", "克尔苏加德"))).toBe("纳克萨玛斯 · 克尔苏加德");
    expect(formatDrop(drop("纳克萨玛斯", null))).toBe("纳克萨玛斯");
    expect(formatDrop(drop(null, null))).toBe("—");
  });

  it("additional 追加挂点以「 / 」追加在主挂点后", () => {
    const multi = {
      ...drop("纳克萨玛斯", "克尔苏加德（10N）", 15990),
      additional: [
        { ...drop("纳克萨玛斯", "克尔苏加德（25N）", 30061), rate: 0.03 },
        { ...drop(null, null), entry: 123 },
      ],
    };
    expect(formatDrop(multi)).toBe(
      "纳克萨玛斯 · 克尔苏加德（10N） (#15990) / 纳克萨玛斯 · 克尔苏加德（25N） (#30061) / #123",
    );
    expect(
      formatDrop({ ...drop(null, null), additional: [{ ...drop(null, null), entry: 7 }] }),
    ).toBe("#7");
  });

  it("有 entry 时在 Boss 后追加 (#entry)，Boss 为空只显 #entry", () => {
    expect(formatDrop(drop("纳克萨玛斯", "克尔苏加德", 15990))).toBe(
      "纳克萨玛斯 · 克尔苏加德 (#15990)",
    );
    expect(formatDrop(drop(null, null, 15990))).toBe("#15990");
    expect(formatDrop(drop("纳克萨玛斯", "克尔苏加德", 0))).toBe("纳克萨玛斯 · 克尔苏加德");
  });

  it("formatDropSpot 单挂点忽略 additional", () => {
    expect(formatDropSpot(drop("纳克萨玛斯", "克尔苏加德（25N）", 30061))).toBe(
      "纳克萨玛斯 · 克尔苏加德（25N） (#30061)",
    );
  });
});
