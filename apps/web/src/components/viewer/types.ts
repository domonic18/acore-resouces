import type { CameraPreset } from "@/lib/m2/camera";

export type { CameraPreset };

export const PRESET_LABELS: Record<CameraPreset, string> = {
  default: "默认视角",
  front: "正面",
  back: "背面",
  left: "左侧",
  right: "右侧",
  top: "顶部",
  bottom: "底部",
};
