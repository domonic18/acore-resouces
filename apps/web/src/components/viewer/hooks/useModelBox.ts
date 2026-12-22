import { useMemo } from "react";
import { computeModelBox, type ModelBox } from "@/lib/m2/camera";
import type { ParsedM2 } from "@/lib/m2/types";

/** 按解析结果的顶点包围盒取景/布光，同一 parsed 只算一次。 */
export function useModelBox(parsed: ParsedM2): ModelBox {
  return useMemo(() => computeModelBox(parsed), [parsed]);
}
