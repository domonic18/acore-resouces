import { describe, expect, it } from "vitest";
import {
  DEFAULT_ORDER,
  DEFAULT_SORT,
  computeResourceTags,
  formatDateInputValue,
  formatDrop,
  getEndOfDay,
  getStartOfDay,
  hasOfficialItemData,
  matchesOriginFilter,
  matchesResourceSearch,
  matchesStatusFilter,
  matchesTagFilter,
  matchesUpdatedAtFilter,
  pageButtons,
  parseDateInputValue,
  parseResourceTagList,
  parseSortKey,
  parseSortOrder,
  parseStatusTagList,
  sortResources,
} from "./resourceList";
import type { Resource } from "@/shared/types";
import { compareTier } from "@/shared/resourceTypes";

function makeResource(overrides: Record<string, unknown> = {}): Resource {
  return {
    id: 1,
    resource_type: "mount",
    name: "Test Mount",
    model_folder: "testmount",
    debug_status: "pending",
    added_status: "not_added",
    tags: [],
    updated_at: "2026-12-18T12:00:00.000Z",
    created_at: "2026-12-01T00:00:00.000Z",
    drop: {},
    dbc: {},
    db: {},
    official_db: {},
    ...overrides,
  } as unknown as Resource;
}

describe("URL 查询参数解析", () => {
  it("parseSortKey 合法值透传，非法/缺省回落默认", () => {
    expect(parseSortKey("id")).toBe("id");
    expect(parseSortKey("bogus")).toBe(DEFAULT_SORT);
    expect(parseSortKey(null)).toBe(DEFAULT_SORT);
  });

  it("parseSortOrder 合法值透传，非法/缺省回落默认", () => {
    expect(parseSortOrder("asc")).toBe("asc");
    expect(parseSortOrder("sideways")).toBe(DEFAULT_ORDER);
    expect(parseSortOrder(null)).toBe(DEFAULT_ORDER);
  });

  it("parseStatusTagList 过滤非法值与空项", () => {
    expect(parseStatusTagList("passed, conflict ,bogus,")).toEqual(["passed", "conflict"]);
    expect(parseStatusTagList(null)).toEqual([]);
    expect(parseStatusTagList("")).toEqual([]);
  });

  it("parseResourceTagList 过滤非法值与空项", () => {
    expect(parseResourceTagList("unofficial,nope,no_official_data")).toEqual([
      "unofficial",
      "no_official_data",
    ]);
    expect(parseResourceTagList(null)).toEqual([]);
  });
});

describe("掉落文案格式化", () => {
  const drop = (instance: string | null, boss: string | null, entry: number | null = null) => ({
    source: "creature" as const,
    entry,
    instance,
    boss,
    rate: null,
    set_lootid: false,
  });
  it("拼接副本与 Boss，缺省回落破折号", () => {
    expect(formatDrop(drop("纳克萨玛斯", "克尔苏加德"))).toBe("纳克萨玛斯 · 克尔苏加德");
    expect(formatDrop(drop("纳克萨玛斯", null))).toBe("纳克萨玛斯");
    expect(formatDrop(drop(null, null))).toBe("—");
  });

  it("有 entry 时在 Boss 后追加 (#entry)，Boss 为空只显 #entry", () => {
    expect(formatDrop(drop("纳克萨玛斯", "克尔苏加德", 15990))).toBe(
      "纳克萨玛斯 · 克尔苏加德 (#15990)",
    );
    expect(formatDrop(drop(null, null, 15990))).toBe("#15990");
    expect(formatDrop(drop("纳克萨玛斯", "克尔苏加德", 0))).toBe("纳克萨玛斯 · 克尔苏加德");
  });
});

describe("日期输入解析", () => {
  it("formatDateInputValue 输出 YYYY-MM-DD", () => {
    expect(formatDateInputValue(new Date(2026, 0, 5))).toBe("2026-01-05");
  });

  it("parseDateInputValue 接受合法日期、拒绝非法格式与回卷日期", () => {
    const date = parseDateInputValue("2026-12-18");
    expect(date).not.toBeNull();
    expect(date?.getFullYear()).toBe(2026);
    expect(date?.getMonth()).toBe(11);
    expect(date?.getDate()).toBe(18);
    expect(parseDateInputValue("2026-02-30")).toBeNull();
    expect(parseDateInputValue("2026/12/18")).toBeNull();
    expect(parseDateInputValue("")).toBeNull();
  });

  it("getStartOfDay / getEndOfDay 覆盖当天边界", () => {
    const base = new Date(2026, 5, 15, 13, 24, 35, 500);
    expect(getStartOfDay(base).getHours()).toBe(0);
    expect(getStartOfDay(base).getMinutes()).toBe(0);
    expect(getEndOfDay(base).getHours()).toBe(23);
    expect(getEndOfDay(base).getMilliseconds()).toBe(999);
  });
});

describe("updated_at 时间范围过滤", () => {
  const localNoon = new Date(2026, 11, 18, 12, 0, 0).toISOString();

  it("范围内命中、范围外剔除", () => {
    const resource = makeResource({ updated_at: localNoon });
    expect(matchesUpdatedAtFilter(resource, "2026-12-18", "2026-12-18")).toBe(true);
    expect(matchesUpdatedAtFilter(resource, "2026-12-19", null)).toBe(false);
    expect(matchesUpdatedAtFilter(resource, null, "2026-12-17")).toBe(false);
  });

  it("无 updated_at 或非法值不命中；非法边界被忽略", () => {
    expect(matchesUpdatedAtFilter(makeResource({ updated_at: null }), null, null)).toBe(false);
    expect(matchesUpdatedAtFilter(makeResource({ updated_at: "not-a-date" }), null, null)).toBe(
      false,
    );
    expect(matchesUpdatedAtFilter(makeResource({ updated_at: localNoon }), "bad", "bad")).toBe(
      true,
    );
  });
});

describe("sortResources", () => {
  const items = [
    makeResource({ id: 3, name: "C" }),
    makeResource({ id: 1, name: "A" }),
    makeResource({ id: 2, name: "B" }),
  ];

  it("按 id 升降序排序且不修改原数组", () => {
    const asc = sortResources(items, "id", "asc");
    expect(asc.map((r) => r.id)).toEqual([1, 2, 3]);
    const desc = sortResources(items, "id", "desc");
    expect(desc.map((r) => r.id)).toEqual([3, 2, 1]);
    expect(items.map((r) => r.id)).toEqual([3, 1, 2]);
  });

  it("按资源名排序，name 为空时用 model_folder 占位", () => {
    const byName = sortResources(
      [
        makeResource({ id: 1, name: "", model_folder: "zeta" }),
        makeResource({ id: 2, name: "alpha", model_folder: "x" }),
      ],
      "resource",
      "asc",
    );
    expect(byName.map((r) => r.id)).toEqual([2, 1]);
  });

  it("星级按 一星→五星 数值顺序排序，未设置排最后且不随升降序翻转", () => {
    expect(compareTier("二星", "四星")).toBeLessThan(0);
    expect(["五星", "一星", "三星"].sort(compareTier)).toEqual(["一星", "三星", "五星"]);

    const tiered = [
      makeResource({ id: 1, star_rating: "五星" }),
      makeResource({ id: 2, star_rating: "一星" }),
      makeResource({ id: 3, star_rating: "三星" }),
      makeResource({ id: 4, star_rating: null }),
    ];
    expect(sortResources(tiered, "tier", "asc").map((r) => r.id)).toEqual([2, 3, 1, 4]);
    expect(sortResources(tiered, "tier", "desc").map((r) => r.id)).toEqual([1, 3, 2, 4]);
  });
});

describe("分页按钮", () => {
  it("总页数 ≤7 时全部展开", () => {
    expect(pageButtons(5, 1)).toEqual([1, 2, 3, 4, 5]);
  });

  it("首页附近与尾部附近省略中间页", () => {
    expect(pageButtons(10, 1)).toEqual([1, 2, 3, 4, "...", 10]);
    expect(pageButtons(10, 3)).toEqual([1, 2, 3, 4, "...", 10]);
    expect(pageButtons(10, 9)).toEqual([1, "...", 7, 8, 9, 10]);
  });

  it("中间页两侧各保留省略号", () => {
    expect(pageButtons(10, 5)).toEqual([1, "...", 4, 5, 6, "...", 10]);
  });
});

describe("标签与筛选", () => {
  it("computeResourceTags 只识别已登记的标签", () => {
    expect(computeResourceTags(makeResource({ tags: ["unofficial", "other"] }))).toEqual([
      "unofficial",
    ]);
    expect(computeResourceTags(makeResource({ tags: undefined }))).toEqual([]);
  });

  it("matchesStatusFilter 组内为或，组间为且", () => {
    const resource = makeResource({ debug_status: "passed", added_status: "official" });
    expect(matchesStatusFilter(resource, [])).toBe(true);
    expect(matchesStatusFilter(resource, ["passed"])).toBe(true);
    expect(matchesStatusFilter(resource, ["pending"])).toBe(false);
    expect(matchesStatusFilter(resource, ["passed", "official"])).toBe(true);
    expect(matchesStatusFilter(resource, ["passed", "testing"])).toBe(false);
  });

  it("冲突筛选命中 duplicate_issues 非空的资源", () => {
    const conflicted = makeResource({ duplicate_issues: [{ message: "dup" }] });
    expect(matchesStatusFilter(conflicted, ["conflict"])).toBe(true);
    expect(matchesStatusFilter(makeResource(), ["conflict"])).toBe(false);
  });

  it("matchesTagFilter 空选放行，选中标签命中", () => {
    const resource = makeResource({ tags: ["unofficial"] });
    expect(matchesTagFilter(resource, [])).toBe(true);
    expect(matchesTagFilter(resource, ["unofficial"])).toBe(true);
    expect(matchesTagFilter(resource, ["no_official_data"])).toBe(false);
  });

  it("hasOfficialItemData 以物品 ID 与 wowhead 链接一致为准", () => {
    const official = makeResource({
      dbc: { item: { id: 12345 } },
      official_db: { item_wowhead_url: "https://www.wowhead.com/item=12345" },
    });
    const custom = makeResource({
      dbc: { item: { id: 91310 } },
      official_db: { item_wowhead_url: "https://www.wowhead.com/item=12345" },
    });
    expect(hasOfficialItemData(official)).toBe(true);
    expect(hasOfficialItemData(custom)).toBe(false);
    expect(hasOfficialItemData(makeResource())).toBe(false);
    expect(matchesOriginFilter(custom, "official")).toBe(false);
    expect(matchesOriginFilter(custom, "custom")).toBe(true);
  });
});

describe("matchesResourceSearch", () => {
  const resource = makeResource({
    id: 42,
    name: "Spectral Tiger",
    model_folder: "SpectralTigerMount",
    dbc: { spell: { id: 80001 }, creature_model_data: { model_name: "SpectralTiger.m2" } },
  });

  it("名称/模型文件夹不区分大小写匹配", () => {
    expect(matchesResourceSearch(resource, "spectral")).toBe(true);
    expect(matchesResourceSearch(resource, "tigermount")).toBe(true);
  });

  it("可检索资源 ID、DBC ID 与模型文件名", () => {
    expect(matchesResourceSearch(resource, "42")).toBe(true);
    expect(matchesResourceSearch(resource, "80001")).toBe(true);
    expect(matchesResourceSearch(resource, "spectraltiger.m2")).toBe(true);
    expect(matchesResourceSearch(resource, "nope")).toBe(false);
  });
});
