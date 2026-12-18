import type { ParsedM2 } from "../types";
import { parseM2 } from "./m2";
import { parseSkin } from "./skin";

export { parseM2 } from "./m2";
export { parseSkin } from "./skin";

export async function parseM2WithSkin(
  m2Buffer: ArrayBuffer,
  skinBuffer: ArrayBuffer,
): Promise<ParsedM2> {
  const m2 = parseM2(m2Buffer);
  const skin = parseSkin(skinBuffer);
  return { m2, skin };
}
