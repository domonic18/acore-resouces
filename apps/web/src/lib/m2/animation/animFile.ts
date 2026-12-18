import type { AnimBoneTrackData, AnimFileData, AnimSectionData, SequenceTrackData } from "../types";
import {
  ANIM_BONE_ANIMATION_HEADER_SIZE,
  ANIM_BONE_FLAG_ROTATION,
  ANIM_BONE_FLAG_SCALING,
  ANIM_BONE_FLAG_TRANSLATION,
  ANIM_BONE_REFERENCE_SIZE,
  ANIM_MODERN_ENTRY_SIZE,
  ANIM_MODERN_HEADER_SIZE,
  ANIM_MODERN_MAGIC,
  ANIM_SECTION_HEADER_SIZE,
  ANIM_SECTION_MAGIC,
  BYTES_PER_FLOAT32,
  BYTES_PER_INT16,
  BYTES_PER_UINT32,
  COMPONENTS_PER_QUATERNION,
  COMPONENTS_PER_VECTOR,
  MAX_TRACK_ENTRY_COUNT,
} from "../constants";

// ---------------------------------------------------------------------------
// Modern .anim file parsing (Legion+ / retro-port format)
// ---------------------------------------------------------------------------

function readUint32(buffer: ArrayBuffer, offset: number): number {
  return new DataView(buffer).getUint32(offset, true);
}

export function hasMagicAt(buffer: ArrayBuffer, offset: number, magic: number): boolean {
  if (offset + BYTES_PER_UINT32 > buffer.byteLength) return false;
  return readUint32(buffer, offset) === magic;
}

interface ModernAnimEntry {
  id: number;
  offset: number;
  size: number;
}

function parseModernAnimHeader(
  buffer: ArrayBuffer,
): { version: number; entries: ModernAnimEntry[] } | null {
  if (!hasMagicAt(buffer, 0, ANIM_MODERN_MAGIC)) return null;
  if (buffer.byteLength < ANIM_MODERN_HEADER_SIZE) return null;

  const view = new DataView(buffer);
  const version = view.getUint32(4, true);
  const idCount = view.getUint32(8, true);
  const entryOffset = view.getUint32(16, true);

  if (
    idCount === 0 ||
    entryOffset < ANIM_MODERN_HEADER_SIZE ||
    entryOffset + idCount * ANIM_MODERN_ENTRY_SIZE > buffer.byteLength
  ) {
    return null;
  }

  const entries: ModernAnimEntry[] = [];
  for (let i = 0; i < idCount; i++) {
    const offset = entryOffset + i * ANIM_MODERN_ENTRY_SIZE;
    entries.push({
      id: view.getUint32(offset, true),
      offset: view.getUint32(offset + BYTES_PER_UINT32, true),
      size: view.getUint32(offset + BYTES_PER_UINT32 * 2, true),
    });
  }

  return { version, entries };
}

function readModernVectorValues(reader: BufferReader, count: number): Float32Array {
  const result = new Float32Array(count * COMPONENTS_PER_VECTOR);
  for (let i = 0; i < count * COMPONENTS_PER_VECTOR; i++) {
    result[i] = reader.readFloat32();
  }
  return result;
}

function readModernQuaternionValues(reader: BufferReader, count: number): Int16Array {
  const result = new Int16Array(count * COMPONENTS_PER_QUATERNION);
  for (let i = 0; i < count * COMPONENTS_PER_QUATERNION; i++) {
    result[i] = reader.readInt16();
  }
  return result;
}

class BufferReader {
  private view: DataView;
  private _offset = 0;

  constructor(buffer: ArrayBuffer) {
    this.view = new DataView(buffer);
  }

  get length(): number {
    return this.view.byteLength;
  }

  get offset(): number {
    return this._offset;
  }

  seek(offset: number): void {
    this._offset = offset;
  }

  readInt16(): number {
    const value = this.view.getInt16(this._offset, true);
    this._offset += BYTES_PER_INT16;
    return value;
  }

  readUint32(): number {
    const value = this.view.getUint32(this._offset, true);
    this._offset += BYTES_PER_UINT32;
    return value;
  }

  readFloat32(): number {
    const value = this.view.getFloat32(this._offset, true);
    this._offset += BYTES_PER_FLOAT32;
    return value;
  }
}

function readModernTimestamps(reader: BufferReader, count: number): Uint32Array {
  const result = new Uint32Array(count);
  for (let i = 0; i < count; i++) {
    result[i] = reader.readUint32();
  }
  return result;
}

function parseModernAnimSection(
  buffer: ArrayBuffer,
  offset: number,
  size: number,
): AnimSectionData | null {
  if (
    offset < 0 ||
    size < ANIM_SECTION_HEADER_SIZE ||
    offset + size > buffer.byteLength ||
    !hasMagicAt(buffer, offset, ANIM_SECTION_MAGIC)
  ) {
    return null;
  }

  const view = new DataView(buffer);
  const sectionId = view.getUint32(offset + BYTES_PER_UINT32, true);
  const startFrame = view.getUint32(offset + BYTES_PER_UINT32 * 2, true);
  const endFrame = view.getUint32(offset + BYTES_PER_UINT32 * 3, true);

  const boneOffsetArrayOffset = offset + ANIM_SECTION_HEADER_SIZE;
  const remainingSize = size - ANIM_SECTION_HEADER_SIZE;
  if (remainingSize % ANIM_BONE_REFERENCE_SIZE !== 0) return null;

  const boneCount = remainingSize / ANIM_BONE_REFERENCE_SIZE;
  const reader = new BufferReader(buffer);

  const boneOffsets: number[] = [];
  reader.seek(boneOffsetArrayOffset);
  for (let i = 0; i < boneCount; i++) {
    boneOffsets.push(reader.readUint32());
  }

  const boneAnimations: AnimBoneTrackData[] = [];
  for (const boneOffset of boneOffsets) {
    if (boneOffset === 0) {
      boneAnimations.push({
        boneId: 0,
        translation: null,
        rotation: null,
        scaling: null,
      });
      continue;
    }

    const absoluteOffset = offset + boneOffset;
    if (absoluteOffset + ANIM_BONE_ANIMATION_HEADER_SIZE > buffer.byteLength) {
      boneAnimations.push({
        boneId: 0,
        translation: null,
        rotation: null,
        scaling: null,
      });
      continue;
    }

    reader.seek(absoluteOffset);
    const boneId = reader.readUint32();
    const flags = reader.readUint32();

    let translation: SequenceTrackData | null = null;
    if ((flags & ANIM_BONE_FLAG_TRANSLATION) !== 0) {
      const count = reader.readUint32();
      if (count > 0 && count <= MAX_TRACK_ENTRY_COUNT) {
        translation = {
          timestamps: readModernTimestamps(reader, count),
          values: readModernVectorValues(reader, count),
        };
      }
    }

    let rotation: SequenceTrackData | null = null;
    if ((flags & ANIM_BONE_FLAG_ROTATION) !== 0) {
      const count = reader.readUint32();
      if (count > 0 && count <= MAX_TRACK_ENTRY_COUNT) {
        rotation = {
          timestamps: readModernTimestamps(reader, count),
          values: readModernQuaternionValues(reader, count),
        };
      }
    }

    let scaling: SequenceTrackData | null = null;
    if ((flags & ANIM_BONE_FLAG_SCALING) !== 0) {
      const count = reader.readUint32();
      if (count > 0 && count <= MAX_TRACK_ENTRY_COUNT) {
        scaling = {
          timestamps: readModernTimestamps(reader, count),
          values: readModernVectorValues(reader, count),
        };
      }
    }

    boneAnimations.push({ boneId, translation, rotation, scaling });
  }

  return {
    id: sectionId,
    start: startFrame,
    end: endFrame,
    boneAnimations,
  };
}

function parseModernAnimFile(buffer: ArrayBuffer): AnimFileData | null {
  const header = parseModernAnimHeader(buffer);
  if (!header) return null;

  const sections: AnimSectionData[] = [];
  for (const entry of header.entries) {
    const section = parseModernAnimSection(buffer, entry.offset, entry.size);
    if (section) {
      sections.push(section);
    }
  }

  if (sections.length === 0) return null;
  return { format: "modern", sections };
}

export function parseAnimFile(buffer: ArrayBuffer): AnimFileData {
  const modern = parseModernAnimFile(buffer);
  if (modern) {
    return modern;
  }

  // Treat anything without a MAOF header as legacy raw M2 track data. The
  // legacy path reads timestamps/values using the M2 track outer arrays.
  return { format: "legacy", buffer };
}
