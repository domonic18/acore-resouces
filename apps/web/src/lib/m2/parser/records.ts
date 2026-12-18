import type { M2Bone, M2Material, M2Sequence, M2Texture, M2Track, M2Vertex } from "../types";
import {
  COMPONENTS_PER_UV,
  COMPONENTS_PER_VECTOR,
  MAX_BONE_INFLUENCES,
  TEXTURE_COORD_SETS,
} from "../constants";
import type { BufferReader } from "../buffer";

export function readVertex(reader: BufferReader): M2Vertex {
  const position = reader.readFloat32Array(COMPONENTS_PER_VECTOR);
  const boneWeights = reader.readUint8Array(MAX_BONE_INFLUENCES);
  const boneIndices = reader.readUint8Array(MAX_BONE_INFLUENCES);
  const normal = reader.readFloat32Array(COMPONENTS_PER_VECTOR);
  const textureCoords: Float32Array[] = [];
  for (let i = 0; i < TEXTURE_COORD_SETS; i++) {
    textureCoords.push(reader.readFloat32Array(COMPONENTS_PER_UV));
  }
  return { position, boneWeights, boneIndices, normal, textureCoords };
}

export function readTexture(reader: BufferReader): M2Texture {
  const type = reader.readUint32();
  const flags = reader.readUint32();
  const filenameLength = reader.readUint32();
  const filenameOffset = reader.readUint32();

  const savedOffset = reader.offset;
  reader.seek(filenameOffset);
  const filename = reader.readCString(filenameLength);
  reader.seek(savedOffset);

  return { type, flags, filename };
}

export function readMaterial(reader: BufferReader): M2Material {
  const renderFlags = reader.readUint16();
  const blendingMode = reader.readUint16();
  return { renderFlags, blendingMode };
}

export function readTrack(reader: BufferReader): M2Track {
  const interpolationType = reader.readUint16();
  const globalSequence = reader.readUint16();
  const timestampsCount = reader.readUint32();
  const timestampsOffset = reader.readUint32();
  const valuesCount = reader.readUint32();
  const valuesOffset = reader.readUint32();

  return {
    interpolationType,
    globalSequence,
    timestampsCount,
    timestampsOffset,
    valuesCount,
    valuesOffset,
  };
}

export function readBone(reader: BufferReader): M2Bone {
  const keyBoneID = reader.readInt32();
  const flags = reader.readUint32();
  const parentID = reader.readInt16();
  const submeshID = reader.readInt16();
  const boneNameCRC = reader.readUint32();

  const translation = readTrack(reader);
  const rotation = readTrack(reader);
  const scaling = readTrack(reader);

  const pivotPoint = reader.readFloat32Array(3);
  return {
    keyBoneID,
    flags,
    parentID,
    submeshID,
    boneNameCRC,
    pivotPoint,
    translation,
    rotation,
    scaling,
  };
}

export function readSequence(reader: BufferReader): M2Sequence {
  const id = reader.readUint16();
  const subId = reader.readUint16();
  const length = reader.readUint32();
  const moveSpeed = reader.readFloat32();
  const flags = reader.readUint32();
  const probability = reader.readInt16();
  const order = reader.readUint16();
  const replayMin = reader.readUint32();
  const replayMax = reader.readUint32();
  const blendTime = reader.readUint32();
  const boundsMin = reader.readFloat32Array(3);
  const boundsMax = reader.readFloat32Array(3);
  const radius = reader.readFloat32();
  const variationNext = reader.readInt16();
  const aliasNext = reader.readUint16();

  return {
    id,
    subId,
    length,
    moveSpeed,
    flags,
    probability,
    order,
    replayMin,
    replayMax,
    blendTime,
    boundsMin,
    boundsMax,
    radius,
    variationNext,
    aliasNext,
  };
}
