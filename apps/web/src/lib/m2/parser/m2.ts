import type { M2Bone, M2Data, M2Material, M2Sequence, M2Texture, M2Vertex } from "../types";
import { M2_HEADER_SIZE, M2_MAGIC } from "../constants";
import { BufferReader } from "../buffer";
import { readM2Header, validateBoneLayout } from "./header";
import { readBone, readMaterial, readSequence, readTexture, readVertex } from "./records";

export function parseM2(buffer: ArrayBuffer): M2Data {
  const reader = new BufferReader(buffer);

  const magic = reader.readUint32();
  if (magic !== M2_MAGIC) {
    throw new Error(`Invalid M2 magic: 0x${magic.toString(16)}`);
  }

  const version = reader.readUint32();
  const nameLength = reader.readUint32();
  const nameOffset = reader.readUint32();

  reader.seek(nameOffset);
  const name = reader.readCString(nameLength);

  reader.seek(M2_HEADER_SIZE);

  const {
    globalSequences,
    sequences,
    animationLookup,
    bones,
    vertices,
    textures,
    materials,
    textureLookups,
    boneLookupTable,
  } = readM2Header(reader, version);

  const parsedGlobalSequences: number[] = [];
  if (globalSequences.offset > 0 && globalSequences.count > 0) {
    reader.seek(globalSequences.offset);
    for (let i = 0; i < globalSequences.count; i++) {
      parsedGlobalSequences.push(reader.readUint32());
    }
  }

  const parsedSequences: M2Sequence[] = [];
  if (sequences.offset > 0 && sequences.count > 0) {
    reader.seek(sequences.offset);
    for (let i = 0; i < sequences.count; i++) {
      parsedSequences.push(readSequence(reader));
    }
  }

  const parsedAnimationLookup: number[] = [];
  if (animationLookup.offset > 0 && animationLookup.count > 0) {
    reader.seek(animationLookup.offset);
    for (let i = 0; i < animationLookup.count; i++) {
      parsedAnimationLookup.push(reader.readInt16());
    }
  }

  const parsedBones: M2Bone[] = [];
  if (bones.offset > 0 && bones.count > 0) {
    const boneStride = validateBoneLayout(reader, bones, vertices.offset);
    reader.seek(bones.offset);
    for (let i = 0; i < bones.count; i++) {
      const boneOffset = reader.offset;
      parsedBones.push(readBone(reader));
      // Advance to next bone record for non-standard strides.
      reader.seek(boneOffset + boneStride);
    }
  }

  const parsedVertices: M2Vertex[] = [];
  if (vertices.offset > 0 && vertices.count > 0) {
    reader.seek(vertices.offset);
    for (let i = 0; i < vertices.count; i++) {
      parsedVertices.push(readVertex(reader));
    }
  }

  const parsedTextures: M2Texture[] = [];
  if (textures.offset > 0 && textures.count > 0) {
    reader.seek(textures.offset);
    for (let i = 0; i < textures.count; i++) {
      parsedTextures.push(readTexture(reader));
    }
  }

  const parsedMaterials: M2Material[] = [];
  if (materials.offset > 0 && materials.count > 0) {
    reader.seek(materials.offset);
    for (let i = 0; i < materials.count; i++) {
      parsedMaterials.push(readMaterial(reader));
    }
  }

  const parsedTextureLookups: number[] = [];
  if (textureLookups.offset > 0 && textureLookups.count > 0) {
    reader.seek(textureLookups.offset);
    for (let i = 0; i < textureLookups.count; i++) {
      parsedTextureLookups.push(reader.readInt16());
    }
  }

  const parsedBoneLookups: number[] = [];
  if (boneLookupTable.offset > 0 && boneLookupTable.count > 0) {
    reader.seek(boneLookupTable.offset);
    for (let i = 0; i < boneLookupTable.count; i++) {
      parsedBoneLookups.push(reader.readInt16());
    }
  }

  return {
    version,
    name,
    vertices: parsedVertices,
    bones: parsedBones,
    sequences: parsedSequences,
    animationLookup: parsedAnimationLookup,
    globalSequences: parsedGlobalSequences,
    textures: parsedTextures,
    materials: parsedMaterials,
    textureLookups: parsedTextureLookups,
    boneLookups: parsedBoneLookups,
  };
}
