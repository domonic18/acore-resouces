import { describe, expect, it } from "vitest";
import * as THREE from "three";
import type { M2SkinSubmesh, M2Vertex, ParsedM2 } from "./types";
import {
  CAMERA_FIT_MARGIN,
  DEFAULT_VIEW_DIRECTION,
  computeModelBox,
  fitCameraDistance,
  frameModel,
  presetViewDirection,
} from "./camera";

function expectClose(actual: THREE.Vector3, expected: [number, number, number]): void {
  expect(actual.x).toBeCloseTo(expected[0]);
  expect(actual.y).toBeCloseTo(expected[1]);
  expect(actual.z).toBeCloseTo(expected[2]);
}

function vertex(position: number[]): M2Vertex {
  return {
    position: new Float32Array(position),
    boneWeights: new Uint8Array([1, 0, 0, 0]),
    boneIndices: new Uint8Array([0, 0, 0, 0]),
    normal: new Float32Array([0, 0, 1, 0]),
    textureCoords: [new Float32Array([0, 0])],
  };
}

/** indexCount 是索引数（一个三角形 = 3），与 M2 skin 的 triangleCount 字段同义。 */
function submesh(startTriangle: number, indexCount: number): M2SkinSubmesh {
  return {
    partID: 0,
    level: 0,
    startVertex: 0,
    vertexCount: 0,
    startTriangle,
    triangleCount: indexCount,
    boneCount: 0,
    startBone: 0,
    boneInfluences: 0,
    rootBone: 0,
    centerMass: new Float32Array([0, 0, 0]),
    centerBoundingBox: new Float32Array([0, 0, 0]),
    radius: 0,
  };
}

function parsedWithTriangle(vertices: M2Vertex[]): ParsedM2 {
  return {
    m2: {
      version: 0x104,
      name: "test",
      vertices,
      bones: [],
      sequences: [],
      animationLookup: [],
      globalSequences: [],
      textures: [],
      materials: [],
      textureLookups: [],
      boneLookups: [],
    },
    skin: {
      indices: new Uint16Array([2, 0, 1]),
      triangles: new Uint16Array([0, 1, 2]),
      submeshes: [submesh(0, 3)],
      batches: [],
      skinBoneIndices: new Uint8Array(),
    },
  };
}

const unitBox = new THREE.Box3(new THREE.Vector3(-1, -1, -1), new THREE.Vector3(1, 1, 1));

describe("presetViewDirection", () => {
  it("定向预设在 M2 轴（+X 前 / +Y 左 / +Z 上）上定义，转到 Three 空间后前 = +X、左 = -Z、上 = +Y", () => {
    expectClose(presetViewDirection("front"), [1, 0, 0]);
    expectClose(presetViewDirection("back"), [-1, 0, 0]);
    expectClose(presetViewDirection("left"), [0, 0, -1]);
    expectClose(presetViewDirection("right"), [0, 0, 1]);
    expectClose(presetViewDirection("top"), [0, 1, 0]);
    expectClose(presetViewDirection("bottom"), [0, -1, 0]);
  });

  it("默认预设返回默认观察方向的副本", () => {
    const direction = presetViewDirection("default");
    expectClose(direction, [
      DEFAULT_VIEW_DIRECTION.x,
      DEFAULT_VIEW_DIRECTION.y,
      DEFAULT_VIEW_DIRECTION.z,
    ]);
    expect(direction).not.toBe(DEFAULT_VIEW_DIRECTION);
    expect(direction.length()).toBeCloseTo(1);
  });
});

describe("fitCameraDistance", () => {
  it("单位立方体、FOV 90、方形视口：半边长 1 投影到 tan=1 的视锥，距离 = 2 × margin", () => {
    const distance = fitCameraDistance(unitBox, 90, 1, new THREE.Vector3(0, 0, 1));
    expect(distance).toBeCloseTo(2 * CAMERA_FIT_MARGIN);
  });

  it("margin=1 时恰为 2，观察方向水平旋转不改变立方体的取景距离", () => {
    expect(fitCameraDistance(unitBox, 90, 1, new THREE.Vector3(0, 0, 1), 1)).toBeCloseTo(2);
    expect(fitCameraDistance(unitBox, 90, 1, new THREE.Vector3(1, 0, 0), 1)).toBeCloseTo(2);
  });

  it("宽视口水平视野更大但距离仍由竖直方向决定；窄视口距离变大", () => {
    const narrow = fitCameraDistance(unitBox, 90, 1, new THREE.Vector3(0, 0, 1), 1);
    const wide = fitCameraDistance(unitBox, 90, 2, new THREE.Vector3(0, 0, 1), 1);
    expect(wide).toBeCloseTo(narrow);
    const tall = fitCameraDistance(unitBox, 90, 0.5, new THREE.Vector3(0, 0, 1), 1);
    expect(tall).toBeCloseTo(1 / 0.5 + 1);
  });

  it("顶视 / 底视方向与世界上轴平行时基向量不退化（有限距离）", () => {
    const top = fitCameraDistance(unitBox, 90, 1, new THREE.Vector3(0, 1, 0), 1);
    const bottom = fitCameraDistance(unitBox, 90, 1, new THREE.Vector3(0, -1, 0), 1);
    expect(Number.isFinite(top)).toBe(true);
    expect(top).toBeCloseTo(2);
    expect(bottom).toBeCloseTo(2);
  });
});

describe("frameModel", () => {
  it("相机落在中心 + 方向 × 距离，近远裁剪面按模型半径收紧", () => {
    const model = {
      box: unitBox,
      center: new THREE.Vector3(0, 0, 0),
      radius: Math.sqrt(3),
    };
    const fit = frameModel(model, { fov: 90, aspect: 1 }, new THREE.Vector3(0, 0, 1), 1);
    expectClose(fit.position, [0, 0, 2]);
    expectClose(fit.target, [0, 0, 0]);
    expect(fit.near).toBeCloseTo(Math.sqrt(3) / 100);
    expect(fit.far).toBeCloseTo(Math.sqrt(3) * 100);
  });

  it("小模型近面不低于 0.001、远面不低于 10", () => {
    const tiny = new THREE.Box3(
      new THREE.Vector3(-0.01, -0.01, -0.01),
      new THREE.Vector3(0.01, 0.01, 0.01),
    );
    const model = { box: tiny, center: new THREE.Vector3(), radius: 0.02 };
    const fit = frameModel(model, { fov: 45, aspect: 1 }, presetViewDirection("default"));
    expect(fit.near).toBeCloseTo(0.001);
    expect(fit.far).toBe(10);
  });
});

describe("computeModelBox", () => {
  it("按三角形索引遍历顶点并转到 Three 空间，中心/半径取包围球", () => {
    const parsed = parsedWithTriangle([vertex([1, 2, 3]), vertex([5, 2, 3]), vertex([1, 6, 3])]);
    const { box, center, radius } = computeModelBox(parsed);
    // (x, y, z) → (x, z, -y)：M2 的 y=2..6 变成 Three 的 z = -6..-2
    expectClose(box.min, [1, 3, -6]);
    expectClose(box.max, [5, 3, -2]);
    expectClose(center, [3, 3, -4]);
    expect(radius).toBeCloseTo(Math.sqrt(8));
  });

  it("未被三角形引用的顶点不参与包围盒", () => {
    const parsed = parsedWithTriangle([
      vertex([0, 0, 0]),
      vertex([1, 0, 0]),
      vertex([0, 1, 0]),
      vertex([100, 100, 100]),
    ]);
    const { box } = computeModelBox(parsed);
    expectClose(box.max, [1, 0, 0]);
    expectClose(box.min, [0, 0, -1]);
  });

  it("位置分量缺失（NaN）的顶点被跳过，不污染包围盒", () => {
    const parsed = parsedWithTriangle([vertex([0, 0]), vertex([1, 0, 0]), vertex([0, 1, 0])]);
    const { box } = computeModelBox(parsed);
    expectClose(box.min, [0, 0, -1]);
    expectClose(box.max, [1, 0, 0]);
  });

  it("无有效顶点时回落为单位盒（半径 √3/2）", () => {
    const parsed = parsedWithTriangle([vertex([]), vertex([0]), vertex([Number.NaN, 0, 0])]);
    const { box, radius } = computeModelBox(parsed);
    expectClose(box.min, [-0.5, -0.5, -0.5]);
    expectClose(box.max, [0.5, 0.5, 0.5]);
    expect(radius).toBeCloseTo(Math.sqrt(3) / 2);
  });
});
