import type { M2Track, SequenceTrackData } from "../types";
import {
  BYTES_PER_FLOAT32,
  BYTES_PER_INT16,
  BYTES_PER_UINT32,
  COMPONENTS_PER_QUATERNION,
  COMPONENTS_PER_VECTOR,
  MAX_TRACK_ENTRY_COUNT,
  QUATERNION_VALUE_SIZE_BYTES,
} from "../constants";

// ---------------------------------------------------------------------------
// M2 internal track reading (used for non-external sequences)
// ---------------------------------------------------------------------------

function readTrackTimestamps(
  outerBuffer: ArrayBuffer,
  dataBuffer: ArrayBuffer,
  outerBaseOffset: number,
  dataBaseOffset: number,
  track: M2Track,
  sequenceIndex: number,
): Uint32Array {
  const outerView = new DataView(outerBuffer);
  if (sequenceIndex < 0 || track.timestampsCount <= 0 || sequenceIndex >= track.timestampsCount) {
    return new Uint32Array(0);
  }

  const outerOffset = outerBaseOffset + track.timestampsOffset + sequenceIndex * 8;
  if (outerOffset + 8 > outerBuffer.byteLength) {
    console.warn(
      "[readTrackTimestamps] outer offset out of bounds",
      outerOffset,
      outerBuffer.byteLength,
    );
    return new Uint32Array(0);
  }

  const count = outerView.getUint32(outerOffset, true);
  const offset = outerView.getUint32(outerOffset + BYTES_PER_UINT32, true);

  if (count === 0 || offset === 0 || count > MAX_TRACK_ENTRY_COUNT) {
    return new Uint32Array(0);
  }

  const dataView = new DataView(dataBuffer);
  const dataOffset = dataBaseOffset + offset;
  const dataByteLength = count * BYTES_PER_UINT32;
  if (dataOffset + dataByteLength > dataBuffer.byteLength) {
    console.warn(
      "[readTrackTimestamps] data offset out of bounds",
      dataOffset,
      dataByteLength,
      dataBuffer.byteLength,
    );
    return new Uint32Array(0);
  }

  const result = new Uint32Array(count);
  for (let i = 0; i < count; i++) {
    result[i] = dataView.getUint32(dataOffset + i * BYTES_PER_UINT32, true);
  }
  return result;
}

function readTrackValues(
  outerBuffer: ArrayBuffer,
  dataBuffer: ArrayBuffer,
  outerBaseOffset: number,
  dataBaseOffset: number,
  track: M2Track,
  sequenceIndex: number,
  valueSizeBytes: number,
): Float32Array | Int16Array {
  const outerView = new DataView(outerBuffer);
  if (sequenceIndex < 0 || track.valuesCount <= 0 || sequenceIndex >= track.valuesCount) {
    return valueSizeBytes === QUATERNION_VALUE_SIZE_BYTES ? new Int16Array(0) : new Float32Array(0);
  }

  const outerOffset = outerBaseOffset + track.valuesOffset + sequenceIndex * 8;
  if (outerOffset + 8 > outerBuffer.byteLength) {
    console.warn(
      "[readTrackValues] outer offset out of bounds",
      outerOffset,
      outerBuffer.byteLength,
    );
    return valueSizeBytes === QUATERNION_VALUE_SIZE_BYTES ? new Int16Array(0) : new Float32Array(0);
  }

  const count = outerView.getUint32(outerOffset, true);
  const offset = outerView.getUint32(outerOffset + BYTES_PER_UINT32, true);

  if (count === 0 || offset === 0 || count > MAX_TRACK_ENTRY_COUNT) {
    return valueSizeBytes === QUATERNION_VALUE_SIZE_BYTES ? new Int16Array(0) : new Float32Array(0);
  }

  const dataView = new DataView(dataBuffer);
  const dataOffset = dataBaseOffset + offset;

  if (valueSizeBytes === QUATERNION_VALUE_SIZE_BYTES) {
    const dataByteLength = count * COMPONENTS_PER_QUATERNION * BYTES_PER_INT16;
    if (dataOffset + dataByteLength > dataBuffer.byteLength) {
      console.warn(
        "[readTrackValues] quaternion data out of bounds",
        dataOffset,
        dataByteLength,
        dataBuffer.byteLength,
      );
      return new Int16Array(0);
    }
    const result = new Int16Array(count * COMPONENTS_PER_QUATERNION);
    for (let i = 0; i < count * COMPONENTS_PER_QUATERNION; i++) {
      result[i] = dataView.getInt16(dataOffset + i * BYTES_PER_INT16, true);
    }
    return result;
  }

  const dataByteLength = count * COMPONENTS_PER_VECTOR * BYTES_PER_FLOAT32;
  if (dataOffset + dataByteLength > dataBuffer.byteLength) {
    console.warn(
      "[readTrackValues] vector data out of bounds",
      dataOffset,
      dataByteLength,
      dataBuffer.byteLength,
    );
    return new Float32Array(0);
  }
  const result = new Float32Array(count * COMPONENTS_PER_VECTOR);
  for (let i = 0; i < count * COMPONENTS_PER_VECTOR; i++) {
    result[i] = dataView.getFloat32(dataOffset + i * BYTES_PER_FLOAT32, true);
  }
  return result;
}

export function readM2SequenceTrackData(
  outerBuffer: ArrayBuffer,
  dataBuffer: ArrayBuffer,
  outerBaseOffset: number,
  dataBaseOffset: number,
  track: M2Track,
  sequenceIndex: number,
  valueSizeBytes: number,
): SequenceTrackData {
  return {
    timestamps: readTrackTimestamps(
      outerBuffer,
      dataBuffer,
      outerBaseOffset,
      dataBaseOffset,
      track,
      sequenceIndex,
    ),
    values: readTrackValues(
      outerBuffer,
      dataBuffer,
      outerBaseOffset,
      dataBaseOffset,
      track,
      sequenceIndex,
      valueSizeBytes,
    ),
  };
}
