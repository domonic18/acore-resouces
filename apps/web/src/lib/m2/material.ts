import * as THREE from "three";
import type { M2Data, M2Material, M2SkinData } from "./types";

/** 3.3.5a M2 材质 blending mode 枚举：0 不透明 / 1 alpha 测试 / 2 alpha 混合 / 3 加色 / 4 加色带 alpha / 5–6 乘算。 */
export type M2BlendKind =
  "opaque" | "alphaKey" | "alpha" | "additive" | "additiveAlpha" | "modulate";

export interface BatchMaterialDescriptor {
  blend: M2BlendKind;
  unlit: boolean;
  twoSided: boolean;
  transparent: boolean;
  depthWrite: boolean;
  alphaTest: number;
}

/** 生物皮毛 / 鳞片偏漫反射：压金属度避免整体发蜡，IBL 反射强度同步压低。 */
export const MATERIAL_PROFILE = {
  roughness: 0.82,
  metalness: 0.05,
  envMapIntensity: 0.55,
} as const;

const M2_RENDER_FLAG_UNLIT = 0x1;
const M2_RENDER_FLAG_TWO_SIDED = 0x4;
const ALPHA_KEY_THRESHOLD = 0.5;

const BLEND_KINDS: readonly M2BlendKind[] = [
  "opaque",
  "alphaKey",
  "alpha",
  "additive",
  "additiveAlpha",
  "modulate",
  "modulate",
];

const TRANSPARENT_BLENDS: ReadonlySet<M2BlendKind> = new Set([
  "alpha",
  "additive",
  "additiveAlpha",
  "modulate",
]);

const descriptorCache = new Map<string, BatchMaterialDescriptor>();

/** 把 M2 材质（render flags / blending mode）与 batch 所在 layer 翻译成渲染描述。
 *  相同输入返回同一对象（结果缓存），便于 React 按引用比较决定是否重建材质。 */
export function describeBatchMaterial(
  material: M2Material | undefined,
  layer: number,
): BatchMaterialDescriptor {
  const renderFlags = material?.renderFlags ?? 0;
  const blendingMode = material?.blendingMode ?? 0;
  const cacheKey = `${blendingMode}:${renderFlags}:${layer > 0 ? 1 : 0}`;
  const cached = descriptorCache.get(cacheKey);
  if (cached) return cached;

  const blend = BLEND_KINDS[blendingMode] ?? "opaque";
  const transparent = TRANSPARENT_BLENDS.has(blend);
  // 多层 batch（layer > 0）叠加在基础层之上，只有 alpha 测试层可以写深度
  const depthWrite = !transparent && !(layer > 0 && blend !== "alphaKey");
  const descriptor: BatchMaterialDescriptor = {
    blend,
    unlit: (renderFlags & M2_RENDER_FLAG_UNLIT) !== 0,
    twoSided: (renderFlags & M2_RENDER_FLAG_TWO_SIDED) !== 0,
    transparent,
    depthWrite,
    alphaTest: blend === "alphaKey" ? ALPHA_KEY_THRESHOLD : 0,
  };
  descriptorCache.set(cacheKey, descriptor);
  return descriptor;
}

export interface BlendParameters {
  blending: THREE.Blending;
  blendSrc?: THREE.BlendingSrcFactor;
  blendDst?: THREE.BlendingDstFactor;
  blendEquation?: THREE.BlendingEquation;
}

/** M2 blending mode → Three.js 混合参数（加色 = One/One，不含 alpha 衰减）。 */
export function blendingParameters(blend: M2BlendKind): BlendParameters {
  switch (blend) {
    case "additive":
      return {
        blending: THREE.CustomBlending,
        blendSrc: THREE.OneFactor,
        blendDst: THREE.OneFactor,
        blendEquation: THREE.AddEquation,
      };
    case "additiveAlpha":
      return { blending: THREE.AdditiveBlending };
    case "modulate":
      return { blending: THREE.MultiplyBlending };
    default:
      return { blending: THREE.NormalBlending };
  }
}

/** 按描述构建材质：unlit 走无光照 Basic，其余走带 IBL 的 Standard。 */
export function createBatchMaterial(
  descriptor: BatchMaterialDescriptor,
  map: THREE.Texture | null = null,
): THREE.MeshBasicMaterial | THREE.MeshStandardMaterial {
  const common = {
    color: 0xffffff,
    map,
    side: descriptor.twoSided ? THREE.DoubleSide : THREE.FrontSide,
    transparent: descriptor.transparent,
    depthWrite: descriptor.depthWrite,
    alphaTest: descriptor.alphaTest,
    ...blendingParameters(descriptor.blend),
  };
  if (descriptor.unlit) {
    return new THREE.MeshBasicMaterial(common);
  }
  return new THREE.MeshStandardMaterial({ ...common, ...MATERIAL_PROFILE });
}

export function resolveTextureUrl(
  m2: M2Data,
  batch: M2SkinData["batches"][number],
  textureUrls: Record<number, string>,
): string | null {
  const lookupIndex = batch.textureLookup;
  if (lookupIndex < 0 || lookupIndex >= m2.textureLookups.length) {
    return null;
  }
  const textureIndex = m2.textureLookups[lookupIndex];
  if (textureIndex === undefined || textureIndex < 0 || textureIndex >= m2.textures.length) {
    return null;
  }
  return textureUrls[textureIndex] ?? null;
}
