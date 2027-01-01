import type { Resource } from "@/shared/types";

/** 单挂点文案：「副本 · Boss (#entry)」；缺 Boss 或 entry 自动降级。 */
export function formatDropSpot(
  drop: Pick<Resource["drop"], "entry" | "instance" | "boss">,
): string {
  const entry = drop.entry && drop.entry > 0 ? drop.entry : null;
  const boss = drop.boss ? `${drop.boss}${entry ? ` (#${entry})` : ""}` : entry ? `#${entry}` : "";
  return [drop.instance, boss].filter(Boolean).join(" · ");
}

/** 掉落文案：主挂点与 additional 追加挂点以「 / 」分隔，全空回落破折号。 */
export function formatDrop(drop: Resource["drop"]): string {
  const spots = [drop, ...(drop.additional ?? [])].map(formatDropSpot).filter(Boolean);
  return spots.join(" / ") || "—";
}
