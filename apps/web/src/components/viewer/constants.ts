// Default camera settings（初始值只管首帧，CameraController 随后按模型包围盒重新取景）
export const DEFAULT_CAMERA_POSITION: [number, number, number] = [3, 3, 3];
export const DEFAULT_CAMERA_FOV = 45;

// Model root orientation correction.
// convertM2Position already maps M2 (X=forward, Y=left, Z=up) to Three.js
// (X=right, Y=up, Z=forward), so no extra rotation is required.
export const MODEL_ROOT_ROTATION_X = 0;

// 色调映射：R3F Canvas 默认即 ACESFilmic + sRGB 输出（勿加 flat/linear），这里只调曝光
export const TONE_MAPPING_EXPOSURE = 1.1;
export const MAX_ANISOTROPY = 8;

// 场景光照：半球环境光 + 三点方向光（暖主光 / 冷补光 / 白轮廓光），位置按模型尺度布置
export const HEMISPHERE_SKY_COLOR = 0xfff4e2;
export const HEMISPHERE_GROUND_COLOR = 0x1b2230;
export const HEMISPHERE_INTENSITY = 0.6;

export interface DirectionalLightSpec {
  color: number;
  intensity: number;
  offset: [number, number, number];
}

export const DIRECTIONAL_LIGHTS: readonly DirectionalLightSpec[] = [
  { color: 0xfff1dc, intensity: 2.4, offset: [3, 4.5, 5] },
  { color: 0x9db8ff, intensity: 0.9, offset: [-4, 1.5, 2] },
  { color: 0xffffff, intensity: 1.1, offset: [-1, 3, -5] },
];

// 方向光到模型中心的距离 = 模型半径 × 该系数（方向光只有方向有意义，距离只影响视锥内判定）
export const DIRECTIONAL_LIGHT_DISTANCE_FACTOR = 4;

// 接触阴影：模型脚下的径向渐变贴片
export const CONTACT_SHADOW_SIZE = 256;
export const CONTACT_SHADOW_RADIUS_FACTOR = 2.6;
export const CONTACT_SHADOW_OPACITY = 0.8;

// Grid rendering
export const GRID_FADE_DISTANCE = 25;

// Orbit controls auto-rotate speed
export const AUTO_ROTATE_SPEED = 1.5;

// Zoom factors applied to camera distance
export const ZOOM_IN_FACTOR = 0.8;
export const ZOOM_OUT_FACTOR = 1.25;

// Interval between skeleton diagnostic log outputs (seconds)
export const DIAGNOSTIC_LOG_INTERVAL_SECONDS = 1;

// Available animation playback rate options
export const PLAYBACK_RATE_OPTIONS = [0.25, 0.5, 1, 1.5, 2] as const;
