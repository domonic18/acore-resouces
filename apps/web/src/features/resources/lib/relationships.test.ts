import { describe, expect, it } from "vitest";
import type {
  RelationshipCheckOut,
  RelationshipFieldOut,
  RelationshipRuleOut,
} from "@/shared/types";
import {
  evaluateRelationship,
  isFieldOutOfSpec,
  summarizeRelationshipStatus,
} from "./relationships";

function makeRule(
  mode: "equal" | "expected" | "forbidden" | "allowed",
  fields: Array<
    Partial<RelationshipFieldOut> & { source: "dbc" | "db"; table: string; field: string }
  >,
): RelationshipRuleOut {
  return {
    key: "rule",
    name: "测试规则",
    description: "测试规则描述",
    mode,
    fields: fields.map((field) => ({
      source: field.source,
      table: field.table,
      field: field.field,
      value: field.value ?? null,
      expected: field.expected ?? null,
      allowed: field.allowed ?? null,
    })),
  };
}

function evaluate(rule: RelationshipRuleOut, values: unknown[]): RelationshipCheckOut {
  const dbc: Record<string, unknown> = {};
  const db: Record<string, unknown> = {};
  rule.fields.forEach((field, index) => {
    const side = field.source === "dbc" ? dbc : db;
    const table = (side[field.table] as Record<string, unknown> | undefined) ?? {};
    table[field.field] = values[index] ?? null;
    side[field.table] = table;
  });
  return evaluateRelationship(rule, dbc, db);
}

describe("evaluateRelationship equal 模式", () => {
  const rule = makeRule("equal", [
    { source: "dbc", table: "spell", field: "icon_id" },
    { source: "db", table: "item_template", field: "displayid" },
  ]);

  it("全部相等 → ok，common_value 为首个值", () => {
    const result = evaluate(rule, [123, "123"]);
    expect(result.status).toBe("ok");
    expect(result.common_value).toBe(123);
  });

  it("值不同 → mismatch，common_value 为 null", () => {
    const result = evaluate(rule, [123, 456]);
    expect(result.status).toBe("mismatch");
    expect(result.common_value).toBeNull();
  });

  it("仅剩一个已填字段时按缺失处理，common_value 为 null", () => {
    const result = evaluate(rule, [123, null]);
    expect(result.status).toBe("missing");
    expect(result.common_value).toBeNull();
  });

  it("多个已填字段一致但有缺失 → missing 且保留共同值", () => {
    const multiRule = makeRule("equal", [
      { source: "dbc", table: "spell", field: "icon_id" },
      { source: "db", table: "item_template", field: "displayid" },
      { source: "dbc", table: "item", field: "display_id" },
    ]);
    const result = evaluate(multiRule, [123, 123, null]);
    expect(result.status).toBe("missing");
    expect(result.common_value).toBe(123);
  });

  it("部分缺失时：已填值不一致 → mismatch", () => {
    const multiRule = makeRule("equal", [
      { source: "dbc", table: "spell", field: "icon_id" },
      { source: "db", table: "item_template", field: "displayid" },
      { source: "dbc", table: "item", field: "display_id" },
    ]);
    const result = evaluate(multiRule, [123, 456, null]);
    expect(result.status).toBe("mismatch");
    expect(result.common_value).toBeNull();
  });
});

describe("evaluateRelationship expected 模式", () => {
  it("单字段等于固定值 → ok，保留字段 expected 与 common_value", () => {
    const rule = makeRule("expected", [
      { source: "db", table: "item_template", field: "entry", expected: 97001 },
    ]);
    const result = evaluate(rule, [97001]);
    expect(result.status).toBe("ok");
    expect(result.common_value).toBe(97001);
    expect(result.values[0]?.expected).toBe(97001);
  });

  it("任意字段偏离固定值 → mismatch", () => {
    const rule = makeRule("expected", [
      { source: "db", table: "item_template", field: "entry", expected: 97001 },
      { source: "dbc", table: "spell", field: "spell_id", expected: 97001 },
    ]);
    const result = evaluate(rule, [97001, 97002]);
    expect(result.status).toBe("mismatch");
    expect(result.common_value).toBeNull();
  });

  it("部分缺失且已填值符合 → missing，共享目标值保留", () => {
    const rule = makeRule("expected", [
      { source: "db", table: "item_template", field: "entry", expected: 97001 },
      { source: "dbc", table: "spell", field: "spell_id", expected: 97001 },
    ]);
    const result = evaluate(rule, [97001, null]);
    expect(result.status).toBe("missing");
    expect(result.common_value).toBe(97001);
  });

  it("全缺失 → missing，common_value 为 null", () => {
    const rule = makeRule("expected", [
      { source: "db", table: "item_template", field: "entry", expected: 97001 },
      { source: "dbc", table: "spell", field: "spell_id", expected: 97001 },
    ]);
    const result = evaluate(rule, [null, null]);
    expect(result.status).toBe("missing");
    expect(result.common_value).toBeNull();
  });

  it("多字段不同目标值时 common_value 为 null", () => {
    const rule = makeRule("expected", [
      { source: "db", table: "item_template", field: "spellid_1", expected: 18282 },
      { source: "db", table: "item_template", field: "Quality", expected: 3 },
    ]);
    const result = evaluate(rule, [18282, 3]);
    expect(result.status).toBe("ok");
    expect(result.common_value).toBeNull();
  });
});

describe("evaluateRelationship forbidden 模式", () => {
  it("命中禁止值 → mismatch", () => {
    const rule = makeRule("forbidden", [
      { source: "db", table: "item_template", field: "entry", expected: 97003 },
    ]);
    const result = evaluate(rule, [97003]);
    expect(result.status).toBe("mismatch");
    expect(result.common_value).toBeNull();
  });

  it("未命中且全部有值 → ok", () => {
    const rule = makeRule("forbidden", [
      { source: "db", table: "item_template", field: "entry", expected: 97003 },
    ]);
    const result = evaluate(rule, [97004]);
    expect(result.status).toBe("ok");
    expect(result.common_value).toBeNull();
  });

  it("未命中但字段缺失 → missing", () => {
    const rule = makeRule("forbidden", [
      { source: "db", table: "item_template", field: "entry", expected: 97003 },
    ]);
    const result = evaluate(rule, [null]);
    expect(result.status).toBe("missing");
    expect(result.common_value).toBeNull();
  });
});

describe("evaluateRelationship allowed 模式", () => {
  const rule = makeRule("allowed", [
    { source: "db", table: "item_template", field: "Quality", allowed: [3, 4] },
  ]);

  it("取值在允许集合内 → ok，values 透传 allowed", () => {
    const result = evaluate(rule, ["4"]);
    expect(result.status).toBe("ok");
    expect(result.common_value).toBeNull();
    expect(result.values[0]?.allowed).toEqual([3, 4]);
  });

  it("取值不在允许集合 → mismatch", () => {
    const result = evaluate(rule, [5]);
    expect(result.status).toBe("mismatch");
    expect(result.common_value).toBeNull();
  });

  it("字段缺失 → missing", () => {
    const result = evaluate(rule, [null]);
    expect(result.status).toBe("missing");
    expect(result.common_value).toBeNull();
  });
});

describe("isFieldOutOfSpec", () => {
  it("expected 模式只标记偏离固定值的字段", () => {
    const rule = makeRule("expected", [
      { source: "db", table: "item_template", field: "entry", expected: 97001 },
      { source: "dbc", table: "spell", field: "spell_id", expected: 97001 },
    ]);
    const result = evaluate(rule, [97001, 97002]);
    expect(result.values.map((field) => isFieldOutOfSpec(result, field))).toEqual([false, true]);
  });

  it("forbidden 模式只标记等于禁止值的字段", () => {
    const rule = makeRule("forbidden", [
      { source: "db", table: "item_template", field: "entry", expected: 97003 },
    ]);
    const result = evaluate(rule, [97003]);
    expect(result.values.map((field) => isFieldOutOfSpec(result, field))).toEqual([true]);
  });

  it("allowed 模式只标记不在允许集合内的字段", () => {
    const rule = makeRule("allowed", [
      { source: "db", table: "item_template", field: "Quality", allowed: [3, 4] },
      { source: "db", table: "item_template", field: "InventoryType", allowed: [0] },
    ]);
    const result = evaluate(rule, [5, 0]);
    expect(result.values.map((field) => isFieldOutOfSpec(result, field))).toEqual([true, false]);
  });

  it("equal 无共同值时所有已填字段都视为违规", () => {
    const rule = makeRule("equal", [
      { source: "dbc", table: "spell", field: "icon_id" },
      { source: "db", table: "item_template", field: "displayid" },
      { source: "dbc", table: "item", field: "display_id" },
    ]);
    const result = evaluate(rule, [123, 456, 123]);
    expect(result.values.map((field) => isFieldOutOfSpec(result, field))).toEqual([
      true,
      true,
      true,
    ]);
  });

  it("equal 部分缺失但已填值一致时标记缺失字段为非违规", () => {
    const rule = makeRule("equal", [
      { source: "dbc", table: "spell", field: "icon_id" },
      { source: "db", table: "item_template", field: "displayid" },
      { source: "dbc", table: "item", field: "display_id" },
    ]);
    const result = evaluate(rule, [123, 123, null]);
    expect(result.status).toBe("missing");
    expect(result.values.map((field) => isFieldOutOfSpec(result, field))).toEqual([
      false,
      false,
      false,
    ]);
  });

  it("ok 状态不标记任何字段", () => {
    const rule = makeRule("equal", [
      { source: "dbc", table: "spell", field: "icon_id" },
      { source: "db", table: "item_template", field: "displayid" },
    ]);
    const result = evaluate(rule, [123, 123]);
    expect(result.values.map((field) => isFieldOutOfSpec(result, field))).toEqual([false, false]);
  });
});

describe("summarizeRelationshipStatus", () => {
  const baseRule = makeRule("equal", [
    { source: "dbc", table: "spell", field: "icon_id" },
    { source: "db", table: "item_template", field: "displayid" },
  ]);

  function check(status: RelationshipCheckOut["status"]): RelationshipCheckOut {
    return { rule: baseRule, status, values: [], common_value: null };
  }

  it("空列表 → missing", () => {
    expect(summarizeRelationshipStatus([])).toBe("missing");
  });

  it("mismatch 优先于 missing 与 ok", () => {
    expect(summarizeRelationshipStatus([check("ok"), check("missing"), check("mismatch")])).toBe(
      "mismatch",
    );
  });

  it("无 mismatch 时 missing 优先于 ok", () => {
    expect(summarizeRelationshipStatus([check("ok"), check("missing")])).toBe("missing");
  });

  it("全部 ok → ok", () => {
    expect(summarizeRelationshipStatus([check("ok"), check("ok")])).toBe("ok");
  });
});
