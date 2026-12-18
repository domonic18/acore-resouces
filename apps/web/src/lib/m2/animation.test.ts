import { describe, expect, it } from "vitest";
import {
  buildAnimFileName,
  decompressM2Quaternion,
  isExternalSequence,
  parseAnimFile,
} from "./animation";
import {
  ANIM_MODERN_ENTRY_SIZE,
  ANIM_MODERN_HEADER_SIZE,
  ANIM_MODERN_MAGIC,
  ANIM_SECTION_HEADER_SIZE,
  ANIM_SECTION_MAGIC,
} from "./constants";
import type { M2Sequence } from "./types";

function makeSequence(flags: number): M2Sequence {
  return {
    id: 0,
    subId: 0,
    length: 0,
    moveSpeed: 0,
    flags,
    probability: 0,
    order: 0,
    replayMin: 0,
    replayMax: 0,
    blendTime: 0,
    boundsMin: new Float32Array(3),
    boundsMax: new Float32Array(3),
    radius: 0,
    variationNext: 0,
    aliasNext: 0,
  };
}

describe("buildAnimFileName", () => {
  it("取模型 basename 并补零动画编号", () => {
    expect(buildAnimFileName("Creature\\Foo.m2", 0, 1)).toBe("Foo0000-01.anim");
    expect(buildAnimFileName("models/Foo.M2", 12, 3)).toBe("Foo0012-03.anim");
    expect(buildAnimFileName("Foo", 5, 0)).toBe("Foo0005-00.anim");
  });
});

describe("isExternalSequence", () => {
  it("flags 不含 0x20/0x10/0x100 时读外置 .anim", () => {
    expect(isExternalSequence(makeSequence(0))).toBe(true);
    expect(isExternalSequence(makeSequence(0x20))).toBe(false);
    expect(isExternalSequence(makeSequence(0x10))).toBe(false);
    expect(isExternalSequence(makeSequence(0x100))).toBe(false);
  });

  it("其他位不影响外置判定", () => {
    expect(isExternalSequence(makeSequence(0x1))).toBe(true);
    expect(isExternalSequence(makeSequence(0x2 | 0x4 | 0x8))).toBe(true);
  });
});

describe("decompressM2Quaternion", () => {
  it("按 32767 归一化解压 int16 分量", () => {
    const values = new Int16Array([32767, 0, -32768, -16384, 16384, 32767, 32767, 32767]);
    const first = decompressM2Quaternion(values, 0);
    expect(first[0]).toBeCloseTo(0, 5);
    expect(first[1]).toBeCloseTo(-1, 5);
    expect(first[2]).toBeCloseTo(0, 5);
    expect(first[3]).toBeCloseTo(0.5, 3);

    const second = decompressM2Quaternion(values, 1);
    expect(second[0]).toBeCloseTo(-0.5, 3);
    expect(second[1]).toBeCloseTo(0, 5);
    expect(second[2]).toBeCloseTo(0, 5);
    expect(second[3]).toBeCloseTo(0, 5);
  });

  it("越界索引回落 NaN 而非抛错", () => {
    const result = decompressM2Quaternion(new Int16Array(0), 0);
    expect(result.every((v) => Number.isNaN(v))).toBe(true);
  });
});

describe("parseAnimFile", () => {
  it("无 MAOF 头时按 legacy 原始缓冲处理", () => {
    const buffer = new ArrayBuffer(16);
    const result = parseAnimFile(buffer);
    expect(result.format).toBe("legacy");
    if (result.format === "legacy") {
      expect(result.buffer).toBe(buffer);
    }
  });

  it("解析最小现代 MAOF 文件（一个含零骨骼的 AFID 段）", () => {
    const sectionOffset = ANIM_MODERN_HEADER_SIZE + ANIM_MODERN_ENTRY_SIZE;
    const buffer = new ArrayBuffer(sectionOffset + ANIM_SECTION_HEADER_SIZE);
    const view = new DataView(buffer);
    view.setUint32(0, ANIM_MODERN_MAGIC, true);
    view.setUint32(4, 1, true); // version
    view.setUint32(8, 1, true); // id_count
    view.setUint32(12, 0, true);
    view.setUint32(16, ANIM_MODERN_HEADER_SIZE, true); // entry_offset
    view.setUint32(ANIM_MODERN_HEADER_SIZE, 1, true); // entry id
    view.setUint32(ANIM_MODERN_HEADER_SIZE + 4, sectionOffset, true); // entry offset
    view.setUint32(ANIM_MODERN_HEADER_SIZE + 8, ANIM_SECTION_HEADER_SIZE, true); // entry size
    view.setUint32(sectionOffset, ANIM_SECTION_MAGIC, true);
    view.setUint32(sectionOffset + 4, 7, true); // section id
    view.setUint32(sectionOffset + 8, 2, true); // start frame
    view.setUint32(sectionOffset + 12, 9, true); // end frame

    const result = parseAnimFile(buffer);
    expect(result.format).toBe("modern");
    if (result.format === "modern") {
      expect(result.sections).toHaveLength(1);
      expect(result.sections[0]?.id).toBe(7);
      expect(result.sections[0]?.start).toBe(2);
      expect(result.sections[0]?.end).toBe(9);
      expect(result.sections[0]?.boneAnimations).toEqual([]);
    }
  });
});
