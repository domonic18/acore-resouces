import { describe, expect, it } from "vitest";
import {
  MANAGED_RESOURCE_TYPES,
  PATCH_RESOURCE_TYPES,
  RESOURCE_TYPE_REGISTRY,
  RESOURCE_TYPES,
  resourceTypeFilterSchema,
} from "./resourceTypes";

describe("资源类型注册表派生常量", () => {
  it("RESOURCE_TYPES / MANAGED / PATCH 按注册表 managed/patch 元数据派生", () => {
    expect(RESOURCE_TYPES).toEqual(["mount", "pet", "npc", "costume", "item"]);
    expect(MANAGED_RESOURCE_TYPES).toEqual(["mount", "pet", "costume", "item"]);
    expect(PATCH_RESOURCE_TYPES).toEqual(["mount", "pet", "costume"]);
    expect(RESOURCE_TYPE_REGISTRY.npc.managed).toBe(false);
    expect(RESOURCE_TYPE_REGISTRY.item.patch).toBe(false);
  });

  it("筛选 schema 接受 all 与管理范围类型，拒绝未管理的 npc", () => {
    for (const value of ["all", ...MANAGED_RESOURCE_TYPES]) {
      expect(resourceTypeFilterSchema.safeParse(value).success).toBe(true);
    }
    expect(resourceTypeFilterSchema.safeParse("npc").success).toBe(false);
  });
});
