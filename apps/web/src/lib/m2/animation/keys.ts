import * as THREE from "three";
import type { SequenceTrackData } from "../types";
import {
  COMPONENTS_PER_QUATERNION,
  COMPONENTS_PER_VECTOR,
  MILLISECONDS_PER_SECOND,
  NORMALIZATION_EPSILON,
  QUATERNION_INT16_MAX,
  QUATERNION_INT16_OFFSET,
} from "../constants";
import { atOrThrow, typedAt } from "../access";
import { convertM2Position } from "../coordinates";

// ---------------------------------------------------------------------------
// Keyframe decompression / conversion
// ---------------------------------------------------------------------------

export function decompressM2Quaternion(
  values: Int16Array,
  index: number,
): [number, number, number, number] {
  const offset = index * COMPONENTS_PER_QUATERNION;
  return [
    decompressComponent(typedAt(values, offset)),
    decompressComponent(typedAt(values, offset + 1)),
    decompressComponent(typedAt(values, offset + 2)),
    decompressComponent(typedAt(values, offset + 3)),
  ];
}

function decompressComponent(value: number): number {
  return (
    (value < 0 ? value + QUATERNION_INT16_OFFSET : value - QUATERNION_INT16_MAX) /
    QUATERNION_INT16_MAX
  );
}

export function convertM2Scale(scale: ArrayLike<number>): [number, number, number] {
  // M2 Y/Z axes are swapped when mapped to the skinning coordinate space.
  return [typedAt(scale, 0), typedAt(scale, 2), typedAt(scale, 1)];
}

function convertM2Quaternion(
  q: readonly [number, number, number, number],
): [number, number, number, number] {
  // M2 -> Three.js is a -90 degree rotation around X:
  //   (x, y, z) -> (x, z, -y)
  // Apply the same rotation to the quaternion vector part.
  return [q[0], q[2], -q[1], q[3]];
}

interface VectorKeyframe {
  time: number;
  value: [number, number, number];
}

export function buildVectorKeyframes(
  timestamps: Uint32Array,
  values: Float32Array,
  converter?: (v: readonly [number, number, number]) => [number, number, number],
): number[] | null {
  if (values.length < timestamps.length * COMPONENTS_PER_VECTOR) {
    console.warn("[buildVectorKeyframes] values count mismatch", values.length, timestamps.length);
    return null;
  }

  const keyframes: VectorKeyframe[] = [];
  for (let i = 0; i < timestamps.length; i++) {
    const time = typedAt(timestamps, i) / MILLISECONDS_PER_SECOND;
    if (!Number.isFinite(time)) {
      console.warn("[buildVectorKeyframes] non-finite timestamp at", i, time);
      continue;
    }

    const x = typedAt(values, i * COMPONENTS_PER_VECTOR);
    const y = typedAt(values, i * COMPONENTS_PER_VECTOR + 1);
    const z = typedAt(values, i * COMPONENTS_PER_VECTOR + 2);
    if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) {
      console.warn("[buildVectorKeyframes] non-finite value at", i, x, y, z);
      continue;
    }

    const converted: [number, number, number] = converter ? converter([x, y, z]) : [x, y, z];
    keyframes.push({ time, value: converted });
  }

  if (keyframes.length === 0) {
    return null;
  }

  keyframes.sort((a, b) => a.time - b.time);

  const result: number[] = [];
  for (const { time, value } of keyframes) {
    result.push(time, value[0], value[1], value[2]);
  }
  return result;
}

interface QuaternionKeyframe {
  time: number;
  value: [number, number, number, number];
}

export function buildQuaternionKeyframes(
  timestamps: Uint32Array,
  values: Int16Array,
): number[] | null {
  if (values.length < timestamps.length * 4) {
    console.warn(
      "[buildQuaternionKeyframes] values count mismatch",
      values.length,
      timestamps.length,
    );
    return null;
  }

  const keyframes: QuaternionKeyframe[] = [];
  for (let i = 0; i < timestamps.length; i++) {
    const time = typedAt(timestamps, i) / MILLISECONDS_PER_SECOND;
    if (!Number.isFinite(time)) {
      console.warn("[buildQuaternionKeyframes] non-finite timestamp at", i, time);
      continue;
    }

    const q = decompressM2Quaternion(values, i);
    if (!q.every(Number.isFinite)) {
      console.warn("[buildQuaternionKeyframes] non-finite value at", i, q);
      continue;
    }
    const magnitude = Math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3]);
    if (magnitude <= NORMALIZATION_EPSILON) {
      console.warn("[buildQuaternionKeyframes] zero quaternion at", i, q);
      continue;
    }
    const converted = convertM2Quaternion([
      q[0] / magnitude,
      q[1] / magnitude,
      q[2] / magnitude,
      q[3] / magnitude,
    ]);
    keyframes.push({ time, value: converted });
  }

  if (keyframes.length === 0) {
    return null;
  }

  keyframes.sort((a, b) => a.time - b.time);

  const result: number[] = [];
  for (const { time, value } of keyframes) {
    result.push(time, value[0], value[1], value[2], value[3]);
  }
  return result;
}

// ---------------------------------------------------------------------------
// Per-bone Three.js KeyframeTrack builders
// ---------------------------------------------------------------------------

/** M2 translation 轨道值相对骨骼 pivot 偏移，补齐 bind pose 后为相对父骨局部坐标 */
export function buildTranslationTrack(
  boneName: string,
  data: SequenceTrackData,
  basePosition: readonly [number, number, number],
): THREE.KeyframeTrack | null {
  const keyframes = buildVectorKeyframes(
    data.timestamps,
    data.values as Float32Array,
    convertM2Position,
  );
  if (!keyframes) return null;
  for (let i = 1; i < keyframes.length; i += 4) {
    keyframes[i] = atOrThrow(keyframes, i) + basePosition[0];
    keyframes[i + 1] = atOrThrow(keyframes, i + 1) + basePosition[1];
    keyframes[i + 2] = atOrThrow(keyframes, i + 2) + basePosition[2];
  }
  return new THREE.VectorKeyframeTrack(
    `${boneName}.position`,
    keyframes.filter((_, i) => i % 4 === 0),
    keyframes.filter((_, i) => i % 4 !== 0),
  );
}

export function buildRotationTrack(
  boneName: string,
  data: SequenceTrackData,
): THREE.KeyframeTrack | null {
  const keyframes = buildQuaternionKeyframes(data.timestamps, data.values as Int16Array);
  if (!keyframes) return null;
  return new THREE.QuaternionKeyframeTrack(
    `${boneName}.quaternion`,
    keyframes.filter((_, i) => i % 5 === 0),
    keyframes.filter((_, i) => i % 5 !== 0),
  );
}

export function buildScaleTrack(
  boneName: string,
  data: SequenceTrackData,
): THREE.KeyframeTrack | null {
  const keyframes = buildVectorKeyframes(
    data.timestamps,
    data.values as Float32Array,
    convertM2Scale,
  );
  if (!keyframes) return null;
  return new THREE.VectorKeyframeTrack(
    `${boneName}.scale`,
    keyframes.filter((_, i) => i % 4 === 0),
    keyframes.filter((_, i) => i % 4 !== 0),
  );
}
