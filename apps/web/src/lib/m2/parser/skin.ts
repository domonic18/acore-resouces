import type { M2SkinBatch, M2SkinData, M2SkinSubmesh } from "../types";
import { SKIN_MAGIC } from "../constants";
import { BufferReader } from "../buffer";

function readSkinSubmesh(reader: BufferReader): M2SkinSubmesh {
  const partID = reader.readUint16();
  const level = reader.readUint16();
  const startVertex = reader.readUint16();
  const vertexCount = reader.readUint16();
  const startTriangle = reader.readUint16();
  const triangleCount = reader.readUint16();
  const boneCount = reader.readUint16();
  const startBone = reader.readUint16();
  const boneInfluences = reader.readUint16();
  const rootBone = reader.readUint16();
  const centerMass = reader.readFloat32Array(3);
  const centerBoundingBox = reader.readFloat32Array(3);
  const radius = reader.readFloat32();

  return {
    partID,
    level,
    startVertex,
    vertexCount,
    startTriangle,
    triangleCount,
    boneCount,
    startBone,
    boneInfluences,
    rootBone,
    centerMass,
    centerBoundingBox,
    radius,
  };
}

function readSkinBatch(reader: BufferReader): M2SkinBatch {
  const flags = reader.readUint16();
  const shaderID = reader.readUint16();
  const submeshIndex = reader.readUint16();
  const submeshIndex2 = reader.readUint16();
  const vertexColorAnimationIndex = reader.readInt16();
  const materialIndex = reader.readUint16();
  const layer = reader.readUint16();
  const opCount = reader.readUint16();
  const textureLookup = reader.readUint16();
  const textureMappingIndex = reader.readUint16();
  const transparencyAnimationLookup = reader.readUint16();
  const uvAnimationLookup = reader.readUint16();

  return {
    flags,
    shaderID,
    submeshIndex,
    submeshIndex2,
    vertexColorAnimationIndex,
    materialIndex,
    layer,
    opCount,
    textureLookup,
    textureMappingIndex,
    transparencyAnimationLookup,
    uvAnimationLookup,
  };
}

interface NofsHeader {
  count: number;
  offset: number;
}

function readNofs(reader: BufferReader): NofsHeader {
  return {
    count: reader.readUint32(),
    offset: reader.readUint32(),
  };
}

export function parseSkin(buffer: ArrayBuffer): M2SkinData {
  const reader = new BufferReader(buffer);

  const magic = reader.readUint32();
  if (magic !== SKIN_MAGIC) {
    throw new Error(`Invalid skin magic: 0x${magic.toString(16)}`);
  }

  const indicesNofs = readNofs(reader);
  const trianglesNofs = readNofs(reader);
  const boneIndicesNofs = readNofs(reader);
  const submeshesNofs = readNofs(reader);
  const batchesNofs = readNofs(reader);

  let indices: Uint16Array;
  if (indicesNofs.offset > 0 && indicesNofs.count > 0) {
    reader.seek(indicesNofs.offset);
    indices = reader.readUint16Array(indicesNofs.count);
  } else {
    indices = new Uint16Array(0);
  }

  let triangles: Uint16Array;
  if (trianglesNofs.offset > 0 && trianglesNofs.count > 0) {
    reader.seek(trianglesNofs.offset);
    triangles = reader.readUint16Array(trianglesNofs.count);
  } else {
    triangles = new Uint16Array(0);
  }

  let skinBoneIndices: Uint8Array = new Uint8Array(0);
  if (boneIndicesNofs.offset > 0 && boneIndicesNofs.count > 0) {
    reader.seek(boneIndicesNofs.offset);
    const byteCount = boneIndicesNofs.count * 4;
    skinBoneIndices = reader.readUint8Array(byteCount);
  }

  const submeshes: M2SkinSubmesh[] = [];
  if (submeshesNofs.offset > 0 && submeshesNofs.count > 0) {
    reader.seek(submeshesNofs.offset);
    for (let i = 0; i < submeshesNofs.count; i++) {
      submeshes.push(readSkinSubmesh(reader));
    }
  }

  const batches: M2SkinBatch[] = [];
  if (batchesNofs.offset > 0 && batchesNofs.count > 0) {
    reader.seek(batchesNofs.offset);
    for (let i = 0; i < batchesNofs.count; i++) {
      batches.push(readSkinBatch(reader));
    }
  }

  return { indices, triangles, submeshes, batches, skinBoneIndices };
}
