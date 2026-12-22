import { normalizeInt } from "./detailHelpers";
import type {
  RelationshipCheckOut,
  RelationshipFieldOut,
  RelationshipRuleOut,
} from "@/shared/types";

export type RelationshipStatus = "ok" | "mismatch" | "missing";

/**
 * 关联校验的前端求值。
 *
 * 规则定义（字段与判定模式）来自后端
 * GET /api/resources/{type}/{id}/relationships，本文件只负责
 * 拿表单里的实时值按同一套语义（equal / expected / forbidden / allowed）跑一遍比较——
 * 编辑页需要在用户改字段时立刻反馈，而后端判定的是已保存的 YAML。
 */

interface Evaluation {
  status: RelationshipStatus;
  commonValue: number | null;
}

function getFieldValue(
  spec: { source: string; table: string; field: string },
  liveDbc: Record<string, unknown>,
  liveDb: Record<string, unknown>,
): unknown {
  const sourceData = spec.source === "dbc" ? liveDbc : liveDb;
  const tableData = sourceData[spec.table] as Record<string, unknown> | undefined;
  return tableData?.[spec.field];
}

function sharedTarget(targets: (number | null)[]): number | null {
  const distinct = new Set(targets.filter((target): target is number => target !== null));
  if (distinct.size !== 1) return null;
  const [only] = Array.from(distinct);
  return only ?? null;
}

function evaluateEqual(values: RelationshipFieldOut[]): Evaluation {
  const normalized = values.map((v) => normalizeInt(v.value));
  const present = normalized.filter((v): v is number => v !== null);
  if (values.length === 0) return { status: "missing", commonValue: null };
  if (present.length === values.length) {
    const first = present[0] ?? null;
    const allMatch = first !== null && present.every((v) => v === first);
    return { status: allMatch ? "ok" : "mismatch", commonValue: allMatch ? first : null };
  }
  if (present.length > 1) {
    const first = present[0] ?? null;
    const allMatch = first !== null && present.every((v) => v === first);
    return { status: allMatch ? "missing" : "mismatch", commonValue: allMatch ? first : null };
  }
  return { status: "missing", commonValue: null };
}

function evaluateExpected(values: RelationshipFieldOut[]): Evaluation {
  const normalized = values.map((v) => normalizeInt(v.value));
  const targets = values.map((v) => normalizeInt(v.expected));
  const violated = normalized.some((value, index) => {
    const target = targets[index] ?? null;
    return value !== null && target !== null && value !== target;
  });
  if (violated) return { status: "mismatch", commonValue: null };
  const shared = sharedTarget(targets);
  if (normalized.some((value) => value === null)) {
    const hasPresent = normalized.some((value) => value !== null);
    return { status: "missing", commonValue: hasPresent ? shared : null };
  }
  return { status: "ok", commonValue: shared };
}

function evaluateForbidden(values: RelationshipFieldOut[]): Evaluation {
  const normalized = values.map((v) => normalizeInt(v.value));
  const targets = values.map((v) => normalizeInt(v.expected));
  const hit = normalized.some((value, index) => {
    const target = targets[index] ?? null;
    return value !== null && target !== null && value === target;
  });
  if (hit) return { status: "mismatch", commonValue: null };
  if (normalized.some((value) => value === null)) {
    return { status: "missing", commonValue: null };
  }
  return { status: "ok", commonValue: null };
}

function evaluateAllowed(values: RelationshipFieldOut[]): Evaluation {
  const normalized = values.map((v) => normalizeInt(v.value));
  const outOfSet = normalized.some((value, index) => {
    const allowed = values[index]?.allowed ?? null;
    return value !== null && allowed !== null && !allowed.includes(value);
  });
  if (outOfSet) return { status: "mismatch", commonValue: null };
  if (normalized.some((value) => value === null)) {
    return { status: "missing", commonValue: null };
  }
  return { status: "ok", commonValue: null };
}

/** 按规则求值一组字段，得到与后端同构的校验结果。 */
export function evaluateRelationship(
  rule: RelationshipRuleOut,
  liveDbc: Record<string, unknown>,
  liveDb: Record<string, unknown>,
): RelationshipCheckOut {
  const values: RelationshipFieldOut[] = rule.fields.map((spec) => ({
    source: spec.source,
    table: spec.table,
    field: spec.field,
    value: getFieldValue(spec, liveDbc, liveDb),
    expected: spec.expected ?? null,
    allowed: spec.allowed ?? null,
  }));

  const mode = rule.mode ?? "equal";
  const evaluation =
    mode === "expected"
      ? evaluateExpected(values)
      : mode === "forbidden"
        ? evaluateForbidden(values)
        : mode === "allowed"
          ? evaluateAllowed(values)
          : evaluateEqual(values);

  return {
    rule,
    status: evaluation.status,
    values,
    common_value: evaluation.commonValue,
  };
}

/** 判定某一字段在 mismatch 结果中是否是违规方（用于逐字段高亮）。 */
export function isFieldOutOfSpec(
  result: RelationshipCheckOut,
  field: RelationshipFieldOut,
): boolean {
  if (result.status !== "mismatch") return false;
  const mode = result.rule.mode ?? "equal";
  const value = normalizeInt(field.value);
  const expected = normalizeInt(field.expected);
  if (mode === "expected") return expected !== null && value !== null && value !== expected;
  if (mode === "forbidden") return expected !== null && value !== null && value === expected;
  if (mode === "allowed") {
    const allowed = field.allowed ?? null;
    return value !== null && allowed !== null && !allowed.includes(value);
  }
  if (result.common_value === null) return value !== null;
  return value !== normalizeInt(result.common_value);
}

/** 汇总多个规则的总体状态。 */
export function summarizeRelationshipStatus(results: RelationshipCheckOut[]): RelationshipStatus {
  if (results.length === 0) return "missing";
  if (results.some((r) => r.status === "mismatch")) return "mismatch";
  if (results.some((r) => r.status === "missing")) return "missing";
  return "ok";
}
