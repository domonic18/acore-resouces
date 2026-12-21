import { useMemo, useState } from "react";
import { cn } from "@/shared/utils";
import type { RelationshipCheckOut } from "@/shared/types";
import {
  NODE_HEIGHT,
  NODE_WIDTH,
  STATUS_DASH,
  STATUS_STROKE,
  buildGraphData,
  getEdgeMidpoint,
  getEdgePath,
  getNodeStatus,
  getNodeValueLabel,
} from "./relationshipGraphLayout";

interface RelationshipGraphProps {
  results: RelationshipCheckOut[];
  onSelectTab?: (tab: string) => void;
}

export function RelationshipGraph({ results, onSelectTab }: RelationshipGraphProps) {
  const [hoveredNode, setHoveredNode] = useState<string | null>(null);
  const [hoveredEdge, setHoveredEdge] = useState<string | null>(null);
  // 触屏点击固定高亮，避免与鼠标悬停（iOS 点击前会先触发 mouseenter）互相干扰
  const [pinnedEdge, setPinnedEdge] = useState<string | null>(null);

  const { nodes, edges, positions, width, height } = useMemo(
    () => buildGraphData(results),
    [results],
  );

  const activeEdge = hoveredEdge ?? pinnedEdge;

  const isEdgeHighlighted = (edge: { id: string; from: string; to: string }) =>
    activeEdge === edge.id ||
    (hoveredNode !== null && (edge.from === hoveredNode || edge.to === hoveredNode));

  return (
    <div className="relative overflow-x-auto overscroll-x-contain rounded-md border border-border bg-bg-surface">
      <svg width={width} height={height} className="min-w-full" onClick={() => setPinnedEdge(null)}>
        <defs>
          <marker
            id="arrowhead-ok"
            markerWidth="10"
            markerHeight="7"
            refX="9"
            refY="3.5"
            orient="auto"
          >
            <polygon points="0 0, 10 3.5, 0 7" fill={STATUS_STROKE.ok} />
          </marker>
          <marker
            id="arrowhead-mismatch"
            markerWidth="10"
            markerHeight="7"
            refX="9"
            refY="3.5"
            orient="auto"
          >
            <polygon points="0 0, 10 3.5, 0 7" fill={STATUS_STROKE.mismatch} />
          </marker>
          <marker
            id="arrowhead-missing"
            markerWidth="10"
            markerHeight="7"
            refX="9"
            refY="3.5"
            orient="auto"
          >
            <polygon points="0 0, 10 3.5, 0 7" fill={STATUS_STROKE.missing} />
          </marker>
        </defs>

        {edges.map((edge) => {
          const edgeKey = edge.id;
          const highlighted = isEdgeHighlighted(edge);
          const path = getEdgePath(edge.from, edge.to, positions);
          const midpoint = getEdgeMidpoint(edge.from, edge.to, positions);
          const labelWidth = Math.max(120, edge.label.length * 6 + 16);
          return (
            <g key={edge.id}>
              <path
                d={path}
                fill="none"
                stroke={STATUS_STROKE[edge.status]}
                strokeWidth={highlighted ? 3 : 2}
                strokeDasharray={STATUS_DASH[edge.status]}
                markerEnd={`url(#arrowhead-${edge.status})`}
                opacity={activeEdge && !highlighted ? 0.3 : 1}
                className="pointer-events-none transition-all"
              />
              <path
                d={path}
                fill="none"
                stroke="transparent"
                strokeWidth={14}
                aria-label={edge.label}
                className="cursor-pointer"
                onPointerEnter={(event) => {
                  if (event.pointerType === "mouse") setHoveredEdge(edgeKey);
                }}
                onPointerLeave={(event) => {
                  if (event.pointerType === "mouse") setHoveredEdge(null);
                }}
                onClick={(event) => {
                  event.stopPropagation();
                  setPinnedEdge((prev) => (prev === edgeKey ? null : edgeKey));
                }}
              />
              {activeEdge === edgeKey && (
                <g className="pointer-events-none">
                  <rect
                    x={midpoint.x - labelWidth / 2}
                    y={midpoint.y - 22}
                    width={labelWidth}
                    height={24}
                    rx={4}
                    fill="var(--bg-elevated)"
                    stroke="var(--border)"
                  />
                  <text
                    x={midpoint.x}
                    y={midpoint.y - 6}
                    textAnchor="middle"
                    className="fill-text-secondary text-[10px]"
                  >
                    {edge.label}
                  </text>
                </g>
              )}
            </g>
          );
        })}

        {nodes.map((node) => {
          const isHighlighted =
            hoveredNode === node.id ||
            (hoveredNode !== null &&
              edges.some(
                (e) =>
                  (e.from === hoveredNode && e.to === node.id) ||
                  (e.to === hoveredNode && e.from === node.id),
              ));
          const status = getNodeStatus(node.id, results);

          return (
            <g
              key={node.id}
              transform={`translate(${node.pos.x}, ${node.pos.y})`}
              onPointerEnter={(event) => {
                if (event.pointerType === "mouse") setHoveredNode(node.id);
              }}
              onPointerLeave={(event) => {
                if (event.pointerType === "mouse") setHoveredNode(null);
              }}
              onClick={() => {
                if (node.tab && onSelectTab) onSelectTab(node.tab);
              }}
              className="cursor-pointer"
            >
              <rect
                width={NODE_WIDTH}
                height={NODE_HEIGHT}
                rx={6}
                fill="var(--bg-elevated)"
                stroke={STATUS_STROKE[status]}
                strokeWidth={isHighlighted ? 3 : 2}
                opacity={hoveredNode && !isHighlighted ? 0.4 : 1}
                className="transition-all"
              />
              <g transform="translate(10, 10)">
                <rect
                  width={node.source === "dbc" ? 32 : 28}
                  height={16}
                  rx={8}
                  fill={node.source === "dbc" ? "rgba(168,85,247,0.15)" : "rgba(59,130,246,0.15)"}
                />
                <text
                  x={node.source === "dbc" ? 16 : 14}
                  y={12}
                  textAnchor="middle"
                  className={cn(
                    "text-[9px] font-semibold",
                    node.source === "dbc" ? "fill-purple-400" : "fill-blue-400",
                  )}
                >
                  {node.source.toUpperCase()}
                </text>
              </g>
              <text
                x={NODE_WIDTH / 2}
                y={32}
                textAnchor="middle"
                className="fill-text-primary text-[11px] font-semibold"
              >
                {node.table}
              </text>
              <text
                x={NODE_WIDTH / 2}
                y={50}
                textAnchor="middle"
                className="fill-text-secondary text-[10px]"
              >
                {getNodeValueLabel(node, results)}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
