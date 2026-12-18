import type { RelationshipCheckOut } from "@/shared/types";

export const NODE_WIDTH = 140;
export const NODE_HEIGHT = 64;
const COLUMN_WIDTH = 200;
const ROW_HEIGHT = 90;

const NODE_LAYOUT: Record<string, { x: number; y: number; tab: string }> = {
  "dbc:creature_model_data": { x: 0, y: 0, tab: "creature_model_data" },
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

export interface GraphNode {
  id: string;
  source: "dbc" | "db";
  table: string;
  pos: { x: number; y: number };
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
  width: number;
  height: number;
}

function getNodePosition(nodeId: string) {
  const layout = NODE_LAYOUT[nodeId];
  if (!layout) return { x: 0, y: 0 };
  return {
    x: 40 + layout.x * COLUMN_WIDTH,
    y: 30 + layout.y * ROW_HEIGHT,
  };
}

function formatEdgeLabel(fromField: string, toField: string, value: unknown): string {
  const valueText = value === null || value === undefined ? "—" : String(value);
  return `${fromField} → ${toField}: ${valueText}`;
}

export function getNodeValueLabel(node: GraphNode, results: RelationshipCheckOut[]): string {
  for (const ruleResult of results) {
    const field = ruleResult.values.find(
      (valueItem) => `${valueItem.source}:${valueItem.table}` === node.id,
    );
    if (field) {
      const valueText =
        field.value === null || field.value === undefined ? "—" : String(field.value);
      return `${field.field}: ${valueText}`;
    }
  }
  return "—";
}

export function buildGraphData(results: RelationshipCheckOut[]): GraphData {
  const nodeIds = new Set<string>();
  const edges: GraphEdge[] = [];

  results.forEach((result) => {
    result.values.forEach((field) => nodeIds.add(`${field.source}:${field.table}`));
    for (let i = 0; i < result.values.length - 1; i++) {
      const from = result.values[i];
      const to = result.values[i + 1];
      if (!from || !to) continue;
      edges.push({
        id: `${result.rule.key}-${i}`,
        from: `${from.source}:${from.table}`,
        to: `${to.source}:${to.table}`,
        fromField: from.field,
        toField: to.field,
        status: result.status,
        label: formatEdgeLabel(from.field, to.field, result.common_value),
      });
    }
  });

  const nodes = Array.from(nodeIds).map((id) => {
    const layout = NODE_LAYOUT[id];
    const pos = getNodePosition(id);
    const [source = "", table = ""] = id.split(":");
    return {
      id,
      source: source as "dbc" | "db",
      table,
      pos,
      tab: layout?.tab ?? "",
    };
  });

  const maxX = Math.max(...nodes.map((n) => n.pos.x));
  const maxY = Math.max(...nodes.map((n) => n.pos.y));

  return {
    nodes,
    edges,
    width: maxX + NODE_WIDTH + 40,
    height: maxY + NODE_HEIGHT + 40,
  };
}

export function getEdgePath(from: string, to: string): string {
  const fromPos = getNodePosition(from);
  const toPos = getNodePosition(to);
  const x1 = fromPos.x + NODE_WIDTH;
  const y1 = fromPos.y + NODE_HEIGHT / 2;
  const x2 = toPos.x;
  const y2 = toPos.y + NODE_HEIGHT / 2;
  const cx = (x1 + x2) / 2;
  return `M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}`;
}

export function getEdgeMidpoint(from: string, to: string): { x: number; y: number } {
  const fromPos = getNodePosition(from);
  const toPos = getNodePosition(to);
  return {
    x: (fromPos.x + NODE_WIDTH + toPos.x) / 2,
    y: (fromPos.y + NODE_HEIGHT / 2 + toPos.y + NODE_HEIGHT / 2) / 2,
  };
}

export function getNodeStatus(nodeId: string, edges: GraphEdge[]): EdgeStatus {
  const relatedEdges = edges.filter((e) => e.from === nodeId || e.to === nodeId);
  if (relatedEdges.some((e) => e.status === "mismatch")) return "mismatch";
  if (relatedEdges.some((e) => e.status === "missing")) return "missing";
  if (relatedEdges.every((e) => e.status === "ok")) return "ok";
  return "missing";
}
