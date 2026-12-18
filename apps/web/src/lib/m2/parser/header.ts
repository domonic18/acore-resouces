import {
  BONE_STRIDE_CANDIDATES,
  M2_VERSION_CATACLYSM,
  M2_VERSION_WOTLK,
  STANDARD_BONE_SIZE,
} from "../constants";
import type { BufferReader } from "../buffer";

export interface M2ArrayHeader {
  count: number;
  offset: number;
}

function readM2ArrayHeader(reader: BufferReader): M2ArrayHeader {
  return {
    count: reader.readUint32(),
    offset: reader.readUint32(),
  };
}

export interface M2Header {
  globalSequences: M2ArrayHeader;
  sequences: M2ArrayHeader;
  animationLookup: M2ArrayHeader;
  bones: M2ArrayHeader;
  keyBoneLookup: M2ArrayHeader;
  vertices: M2ArrayHeader;
  colors: M2ArrayHeader;
  textures: M2ArrayHeader;
  transparency: M2ArrayHeader;
  textureAnimations: M2ArrayHeader;
  textureReplaceLookup: M2ArrayHeader;
  materials: M2ArrayHeader;
  boneLookupTable: M2ArrayHeader;
  textureLookups: M2ArrayHeader;
}

/**
 * Read the geometry-relevant headers for WotLK (version 263).
 *
 * WotLK keeps `numViews` and `numSkinProfiles` as two uint32s right after the
 * vertices array. Everything else lines up with the Cataclysm layout.
 */
function readM2HeaderV263(reader: BufferReader): M2Header {
  reader.readUint32(); // global_flags

  const globalSequences = readM2ArrayHeader(reader);
  const sequences = readM2ArrayHeader(reader);
  const animationLookup = readM2ArrayHeader(reader);

  const bones = readM2ArrayHeader(reader);
  const keyBoneLookup = readM2ArrayHeader(reader);

  const vertices = readM2ArrayHeader(reader);

  reader.readUint32(); // numViews
  reader.readUint32(); // numSkinProfiles

  const colors = readM2ArrayHeader(reader);

  const textures = readM2ArrayHeader(reader);
  const transparency = readM2ArrayHeader(reader);
  const textureAnimations = readM2ArrayHeader(reader);
  const textureReplaceLookup = readM2ArrayHeader(reader);

  const materials = readM2ArrayHeader(reader);
  const boneLookupTable = readM2ArrayHeader(reader);

  const textureLookups = readM2ArrayHeader(reader);

  return {
    globalSequences,
    sequences,
    animationLookup,
    bones,
    keyBoneLookup,
    vertices,
    colors,
    textures,
    transparency,
    textureAnimations,
    textureReplaceLookup,
    materials,
    boneLookupTable,
    textureLookups,
  };
}

/**
 * Read the geometry-relevant headers for Cataclysm+ (version 264+).
 *
 * Cataclysm collapses the WotLK view fields into a single `num_skin_profiles`
 * uint32 and adds `texture_combiner_combos` at the end of the header.
 */
function readM2HeaderV264(reader: BufferReader): M2Header {
  reader.readUint32(); // global_flags

  const globalSequences = readM2ArrayHeader(reader);
  const sequences = readM2ArrayHeader(reader);
  const animationLookup = readM2ArrayHeader(reader);

  const bones = readM2ArrayHeader(reader);
  const keyBoneLookup = readM2ArrayHeader(reader);

  const vertices = readM2ArrayHeader(reader);

  reader.readUint32(); // num_skin_profiles

  const colors = readM2ArrayHeader(reader);

  const textures = readM2ArrayHeader(reader);
  const transparency = readM2ArrayHeader(reader);
  const textureAnimations = readM2ArrayHeader(reader);
  const textureReplaceLookup = readM2ArrayHeader(reader);

  const materials = readM2ArrayHeader(reader);
  const boneLookupTable = readM2ArrayHeader(reader);

  const textureLookups = readM2ArrayHeader(reader);

  return {
    globalSequences,
    sequences,
    animationLookup,
    bones,
    keyBoneLookup,
    vertices,
    colors,
    textures,
    transparency,
    textureAnimations,
    textureReplaceLookup,
    materials,
    boneLookupTable,
    textureLookups,
  };
}

export function readM2Header(reader: BufferReader, version: number): M2Header {
  switch (version) {
    case M2_VERSION_WOTLK:
      return readM2HeaderV263(reader);
    case M2_VERSION_CATACLYSM:
      return readM2HeaderV264(reader);
    default:
      throw new Error(
        `Unsupported M2 version: ${version}. Supported versions: ${M2_VERSION_WOTLK} (WotLK), ${M2_VERSION_CATACLYSM} (Cataclysm).`,
      );
  }
}

export function validateBoneLayout(
  reader: BufferReader,
  bonesHeader: M2ArrayHeader,
  verticesOffset: number,
): number {
  if (bonesHeader.count <= 0) return STANDARD_BONE_SIZE;

  for (const size of BONE_STRIDE_CANDIDATES) {
    const endOffset = bonesHeader.offset + bonesHeader.count * size;
    if (endOffset <= verticesOffset && endOffset <= reader.length) {
      return size;
    }
  }

  return STANDARD_BONE_SIZE;
}
