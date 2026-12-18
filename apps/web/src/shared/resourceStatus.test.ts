import { describe, expect, it } from "vitest";
import {
  ADDED_STATUS_OPTIONS,
  DEBUG_STATUS_OPTIONS,
  STAGE_BADGE_CLASS,
  STAGE_LABELS,
  addedStatusLabel,
  debugStatusLabel,
  stageLabel,
} from "./resourceStatus";
import type { AddedStatus, DebugStatus, ResourceStage } from "@/shared/types";

describe("resourceStatus 选项", () => {
  it("调试状态选项覆盖三态且顺序稳定", () => {
    expect(DEBUG_STATUS_OPTIONS).toEqual([
      { value: "pending", label: "待调试" },
      { value: "passed", label: "调试通过" },
      { value: "failed", label: "调试不通过" },
    ]);
  });

  it("添加状态选项覆盖三态且顺序稳定", () => {
    expect(ADDED_STATUS_OPTIONS).toEqual([
      { value: "not_added", label: "未添加" },
      { value: "testing", label: "测试添加" },
      { value: "official", label: "正式添加" },
    ]);
  });

  it("每个阶段都有中文标签与徽标类", () => {
    const stages: ResourceStage[] = ["candidate", "testing", "shipped", "retired", "eliminated"];
    for (const stage of stages) {
      expect(STAGE_LABELS[stage]).toBeTruthy();
      expect(STAGE_BADGE_CLASS[stage]).toMatch(/^badge-/);
    }
  });
});

describe("标签查询", () => {
  it("debugStatusLabel 返回中文标签，未知值回落原值", () => {
    expect(debugStatusLabel("pending")).toBe("待调试");
    expect(debugStatusLabel("passed")).toBe("调试通过");
    expect(debugStatusLabel("unknown" as DebugStatus)).toBe("unknown");
  });

  it("addedStatusLabel 返回中文标签，未知值回落原值", () => {
    expect(addedStatusLabel("not_added")).toBe("未添加");
    expect(addedStatusLabel("official")).toBe("正式添加");
    expect(addedStatusLabel("unknown" as AddedStatus)).toBe("unknown");
  });

  it("stageLabel 返回阶段中文名", () => {
    expect(stageLabel("shipped")).toBe("已上线");
    expect(stageLabel("eliminated")).toBe("已淘汰");
  });
});
