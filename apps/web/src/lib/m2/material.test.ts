import { describe, expect, it } from "vitest";
import * as THREE from "three";
import type { M2Data, M2Material, M2SkinBatch } from "./types";
import {
  MATERIAL_PROFILE,
  blendingParameters,
  createBatchMaterial,
  describeBatchMaterial,
  resolveTextureUrl,
} from "./material";

function material(blendingMode: number, renderFlags = 0): M2Material {
  return { blendingMode, renderFlags };
}

function batch(textureLookup: number): M2SkinBatch {
  return {
    flags: 0,
    shaderID: 0,
    submeshIndex: 0,
    submeshIndex2: 0,
    vertexColorAnimationIndex: 0,
    materialIndex: 0,
    layer: 0,
    opCount: 1,
    textureLookup,
    textureMappingIndex: 0,
    transparencyAnimationLookup: 0,
    uvAnimationLookup: 0,
  };
}

function m2WithLookups(textureLookups: number[], textureCount: number): M2Data {
  return {
    version: 0x104,
    name: "test",
    vertices: [],
    bones: [],
    sequences: [],
    animationLookup: [],
    globalSequences: [],
    textures: Array.from({ length: textureCount }, () => ({
      type: 0,
      flags: 0,
      filename: "",
    })),
    materials: [],
    textureLookups,
    boneLookups: [],
  };
}

describe("describeBatchMaterial", () => {
  it("blending mode 0–6 映射到对应混合类型", () => {
    const kinds = [0, 1, 2, 3, 4, 5, 6].map(
      (mode) => describeBatchMaterial(material(mode), 0).blend,
    );
    expect(kinds).toEqual([
      "opaque",
      "alphaKey",
      "alpha",
      "additive",
      "additiveAlpha",
      "modulate",
      "modulate",
    ]);
  });

  it("缺省材质与越界 blending mode 都按不透明处理", () => {
    expect(describeBatchMaterial(undefined, 0).blend).toBe("opaque");
    expect(describeBatchMaterial(material(99), 0).blend).toBe("opaque");
    expect(describeBatchMaterial(material(0, 0x1 | 0x4), 0)).toMatchObject({
      unlit: true,
      twoSided: true,
    });
    expect(describeBatchMaterial(material(0), 0)).toMatchObject({ unlit: false, twoSided: false });
  });

  it("只有 alpha / 加色 / 乘算走透明管线", () => {
    expect(describeBatchMaterial(material(0), 0).transparent).toBe(false);
    expect(describeBatchMaterial(material(1), 0).transparent).toBe(false);
    expect(describeBatchMaterial(material(2), 0).transparent).toBe(true);
    expect(describeBatchMaterial(material(3), 0).transparent).toBe(true);
    expect(describeBatchMaterial(material(4), 0).transparent).toBe(true);
    expect(describeBatchMaterial(material(5), 0).transparent).toBe(true);
  });

  it("alpha 测试阈值 0.5，其余为 0", () => {
    expect(describeBatchMaterial(material(1), 0).alphaTest).toBe(0.5);
    expect(describeBatchMaterial(material(2), 0).alphaTest).toBe(0);
    expect(describeBatchMaterial(material(0), 0).alphaTest).toBe(0);
  });

  it("透明层不写深度；多层 batch 只有 alpha 测试层写深度", () => {
    expect(describeBatchMaterial(material(0), 0).depthWrite).toBe(true);
    expect(describeBatchMaterial(material(1), 0).depthWrite).toBe(true);
    expect(describeBatchMaterial(material(2), 0).depthWrite).toBe(false);
    expect(describeBatchMaterial(material(0), 1).depthWrite).toBe(false);
    expect(describeBatchMaterial(material(1), 1).depthWrite).toBe(true);
    expect(describeBatchMaterial(material(3), 1).depthWrite).toBe(false);
  });

  it("相同输入返回缓存对象（引用稳定）；layer 只区分是否大于 0，flags 不同则独立", () => {
    const first = describeBatchMaterial(material(2, 0x4), 1);
    const second = describeBatchMaterial(material(2, 0x4), 1);
    const sameLayerBucket = describeBatchMaterial(material(2, 0x4), 2);
    const otherFlags = describeBatchMaterial(material(2, 0x1), 1);
    const baseLayer = describeBatchMaterial(material(2, 0x4), 0);
    expect(second).toBe(first);
    expect(sameLayerBucket).toBe(first);
    expect(otherFlags).not.toBe(first);
    expect(baseLayer).not.toBe(first);
  });
});

describe("blendingParameters", () => {
  it("加色 = One/One 自定义混合（无 alpha 衰减）", () => {
    expect(blendingParameters("additive")).toEqual({
      blending: THREE.CustomBlending,
      blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor,
      blendEquation: THREE.AddEquation,
    });
  });

  it("加色带 alpha 走内置 AdditiveBlending，乘算走 MultiplyBlending", () => {
    expect(blendingParameters("additiveAlpha")).toEqual({ blending: THREE.AdditiveBlending });
    expect(blendingParameters("modulate")).toEqual({ blending: THREE.MultiplyBlending });
  });

  it("不透明 / alpha 测试 / alpha 混合都是 NormalBlending", () => {
    for (const blend of ["opaque", "alphaKey", "alpha"] as const) {
      expect(blendingParameters(blend)).toEqual({ blending: THREE.NormalBlending });
    }
  });
});

describe("createBatchMaterial", () => {
  it("unlit 走 MeshBasicMaterial，其余走带生物材质剖面的 MeshStandardMaterial", () => {
    const unlit = createBatchMaterial(describeBatchMaterial(material(0, 0x1), 0));
    expect(unlit).toBeInstanceOf(THREE.MeshBasicMaterial);
    const lit = createBatchMaterial(describeBatchMaterial(material(0), 0));
    expect(lit).toBeInstanceOf(THREE.MeshStandardMaterial);
    expect(lit).toMatchObject(MATERIAL_PROFILE);
  });

  it("描述字段落到材质：双面、透明、深度写入、alphaTest 与混合参数", () => {
    const opaque = createBatchMaterial(describeBatchMaterial(material(0, 0x4), 0));
    expect(opaque.side).toBe(THREE.DoubleSide);
    expect(opaque.transparent).toBe(false);
    expect(opaque.depthWrite).toBe(true);

    const alphaKey = createBatchMaterial(describeBatchMaterial(material(1), 0));
    expect(alphaKey.side).toBe(THREE.FrontSide);
    expect(alphaKey.alphaTest).toBe(0.5);

    const additive = createBatchMaterial(describeBatchMaterial(material(3), 0));
    expect(additive.transparent).toBe(true);
    expect(additive.depthWrite).toBe(false);
    expect(additive.blending).toBe(THREE.CustomBlending);
    expect(additive.blendSrc).toBe(THREE.OneFactor);
    expect(additive.blendDst).toBe(THREE.OneFactor);
  });

  it("贴图参数直接挂到 map", () => {
    const texture = new THREE.Texture();
    const withMap = createBatchMaterial(describeBatchMaterial(material(0), 0), texture);
    expect(withMap.map).toBe(texture);
    expect(createBatchMaterial(describeBatchMaterial(material(0), 0)).map).toBeNull();
  });
});

describe("resolveTextureUrl", () => {
  const textureUrls: Record<number, string> = { 0: "/a.blp", 1: "/b.blp" };

  it("batch.textureLookup → textureLookups → textures 三级链命中", () => {
    const m2 = m2WithLookups([1, 0], 2);
    expect(resolveTextureUrl(m2, batch(0), textureUrls)).toBe("/b.blp");
    expect(resolveTextureUrl(m2, batch(1), textureUrls)).toBe("/a.blp");
  });

  it("lookup 越界、贴图索引越界或未解析出 URL 时返回 null", () => {
    const m2 = m2WithLookups([1, 5], 2);
    expect(resolveTextureUrl(m2, batch(-1), textureUrls)).toBeNull();
    expect(resolveTextureUrl(m2, batch(2), textureUrls)).toBeNull();
    expect(resolveTextureUrl(m2, batch(1), textureUrls)).toBeNull();
    expect(resolveTextureUrl(m2WithLookups([0], 1), batch(0), {})).toBeNull();
  });
});
