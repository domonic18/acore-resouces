import { describe, expect, it } from "vitest";
import { convertM2Normal, convertM2Position } from "./coordinates";

describe("convertM2Position", () => {
  it("旋转 -90° 绕 X 轴：(x, y, z) → (x, z, -y)", () => {
    expect(convertM2Position([1, 2, 3])).toEqual([1, 3, -2]);
    expect(convertM2Position([0, 0, 0])).toEqual([0, 0, -0]);
  });

  it("支持 TypedArray 输入", () => {
    expect(convertM2Position(new Float32Array([0.5, -1, 2]))).toEqual([0.5, 2, 1]);
  });

  it("越界分量回落 NaN", () => {
    const [x, y, z] = convertM2Position([1, 2]);
    expect(x).toBe(1);
    expect(y).toBeNaN();
    expect(z).toBe(-2);
  });
});

describe("convertM2Normal", () => {
  it("法线走同一坐标变换", () => {
    expect(convertM2Normal([0, 1, 0])).toEqual([0, 0, -1]);
    expect(convertM2Normal(new Float32Array([1, 0, 0]))).toEqual([1, 0, -0]);
  });
});
