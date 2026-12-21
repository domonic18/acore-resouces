import type { RelationshipCheckOut, RelationshipFieldOut } from "@/shared/types";

export const NODE_WIDTH = 140;
export const NODE_HEIGHT = 64;
const COLUMN_WIDTH = 200;
const ROW_HEIGHT = 90;
const FALLBACK_COLUMNS = 4;

const NODE_LAYOUT: Record<string, { x: number; y: number; tab: string }> = {
  "dbc:creature_model_data": { x: 0, y: 0, tab: "creature_model_data" },
  "db:costume": { x: 0, y: 1, tab: "costume" },
  "dbc:spell": { x: 0, y: 2, tab: "spell" },
  "dbc:item": { x: 1, y: 3, tab: "item" },
  "dbc:creature_display_info": { x: 1, y: 1, tab: "creature_display_info" },
  "db:creature_template": { x: 2, y: 0, tab: "creature_template" },
  "db:creature_model_info": { x: 2, y: 2, tab: "creature_model_info" },
  "db:item_template": { x: 2, y: 3, tab: "item_template" },
};

export const STATUS_STROKE = {
  ok: "var(--relationship-ok)",
  mismatch: "var(--relationship-mismatch)",
  missing: "var(--relationship-missing)",
};

export const STATUS_DASH = {
  ok: "0",
  mismatch: "4 4",
  missing: "4 4",
};

export type EdgeStatus = "ok" | "mismatch" | "missing";

export interface NodePosition {
  x: number;
  y: number;
}

export interface GraphNode {
  id: string;
  source: "dbc" | "db";
  table: string;
  pos: NodePosition;
  tab: string;
}

export interface GraphEdge {
  id: string;
  from: string;
  to: string;
  fromField: string;
  toField: string;
  status: EdgeStatus;
  label: string;
}

export interface GraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
  positions: Record<string, NodePosition>;
  width: number;
  height: number;
}

function nodeIdOf(field: RelationshipFieldOut): string {
  return `${field.source}:${field.table}`;
}

function formatScalar(value: unknown): string {
  return value === null || value === undefined || value === "" ? "—" : String(value);
}

function formatEdgeLabel(
  result: RelationshipCheckOut,
  from: RelationshipFieldOut,
  to: RelationshipFieldOut,
): string {
  const mode = result.rule.mode ?? "equal";
  if (mode === "expected") {
    return `${from.field}=${formatScalar(from.expected)} → ${to.field}=${formatScalar(to.expected)}`;
  }
  if (mode === "forbidden") {
    return `${from.field}≠${formatScalar(from.expected)} / ${to.field}≠${formatScalar(to.expected)}`;
  }
  return `${from.field} → ${to.field}: ${formatScalar(result.common_value)}`;
}

export function getNodeValueLabel(node: GraphNode, results: RelationshipCheckOut[]): string {
  for (const ruleResult of results) {
    const field = ruleResult.values.find((valueItem) => nodeIdOf(valueItem) === node.id);
    if (field) return `${field.field}: ${formatScalar(field.value)}`;
  }
  return "—";
}

function assignPositions(nodeIds: string[]): Record<string, NodePosition> {
  const positions: Record<string, NodePosition> = {};
  const unknown: string[] = [];
  let maxKnownY = 0;
  let hasKnown = false;

  for (const id of nodeIds) {
    const layout = NODE_LAYOUT[id];
    if (!layout) {
      unknown.push(id);
      continue;
    }
    const pos = { x: 40 + layout.x * COLUMN_WIDTH, y: 30 + layout.y * ROW_HEIGHT };
    positions[id] = pos;
    maxKnownY = hasKnown ? Math.max(maxKnownY, pos.y) : pos.y;
    hasKnown = true;
  }

  const baseY = hasKnown ? maxKnownY + ROW_HEIGHT : 30;
  unknown.forEach((id, index) => {
    positions[id] = {
      x: 40 + (index % FALLBACK_COLUMNS) * COLUMN_WIDTH,
      y: baseY + Math.floor(index / FALLBACK_COLUMNS) * ROW_HEIGHT,
    };
  });
  return positions;
}

export function buildGraphData(results: RelationshipCheckOut[]): GraphData {
  const nodeIds = new Set<string>();
  const edges: GraphEdge[] = [];

  results.forEach((result) => {
    result.values.forEach((field) => nodeIds.add(nodeIdOf(field)));
    for (let i = 0; i < result.values.length - 1; i++) {
      const from = result.values[i];
      const to = result.values[i + 1];
      if (!from || !to) continue;
      const fromId = nodeIdOf(from);
      const toId = nodeIdOf(to);
      if (fromId === toId) continue;
      edges.push({
        id: `${result.rule.key}-${i}`,
        from: fromId,
        to: toId,
        fromField: from.field,
        toField: to.field,
        status: result.status,
        label: formatEdgeLabel(result, from, to),
      });
    }
  });

  const ids = Array.from(nodeIds);
  const positions = assignPositions(ids);
  const nodes = ids.map((id) => {
    const [source = "", table = ""] = id.split(":");
    return {
      id,
      source: source as "dbc" | "db",
      table,
      pos: positions[id] ?? { x: 40, y: 30 },
      tab: NODE_LAYOUT[id]?.tab ?? "",
    };
  });

  const maxX = Math.max(0, ...nodes.map((n) => n.pos.x));
  const maxY = Math.max(0, ...nodes.map((n) => n.pos.y));

  return {
    nodes,
    edges,
    positions,
    width: maxX + NODE_WIDTH + 40,
    height: maxY + NODE_HEIGHT + 40,
  };
}

export function getEdgePath(
  from: string,
  to: string,
  positions: Record<string, NodePosition>,
): string {
  const fromPos = positions[from] ?? { x: 40, y: 30 };
  const toPos = positions[to] ?? { x: 40, y: 30 };
  const x1 = fromPos.x + NODE_WIDTH;
  const y1 = fromPos.y + NODE_HEIGHT / 2;
  const x2 = toPos.x;
  const y2 = toPos.y + NODE_HEIGHT / 2;
  const cx = (x1 + x2) / 2;
  return `M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}`;
}

export function getEdgeMidpoint(
  from: string,
  to: string,
  positions: Record<string, NodePosition>,
): NodePosition {
  const fromPos = positions[from] ?? { x: 40, y: 30 };
  const toPos = positions[to] ?? { x: 40, y: 30 };
  return {
    x: (fromPos.x + NODE_WIDTH + toPos.x) / 2,
    y: (fromPos.y + NODE_HEIGHT / 2 + toPos.y + NODE_HEIGHT / 2) / 2,
  };
}

export function getNodeStatus(nodeId: string, results: RelationshipCheckOut[]): EdgeStatus {
  const related = results.filter((result) =>
    result.values.some((field) => nodeIdOf(field) === nodeId),
  );
  if (related.some((result) => result.status === "mismatch")) return "mismatch";
  if (related.some((result) => result.status === "missing")) return "missing";
  if (related.length > 0) return "ok";
  return "missing";
}
