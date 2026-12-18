import type { AnimFileData, AnimSectionData, M2Sequence, ParsedM2 } from "../types";
import {
  ALIAS_NEXT_TERMINATOR,
  ANIM_FILE_EXTENSION,
  ANIM_ID_PADDING,
  SEQUENCE_ALIAS_FLAG,
  SEQUENCE_EXTERNAL_ANIM_MASK,
  SUB_ANIM_ID_PADDING,
} from "../constants";
import { atOrThrow } from "../access";

export function buildAnimFileName(modelName: string, animId: number, subAnimId: number): string {
  const base = modelName.replace(/\\/g, "/").split("/").pop()?.replace(/\.m2$/i, "") ?? "";
  return `${base}${String(animId).padStart(ANIM_ID_PADDING, "0")}-${String(subAnimId).padStart(SUB_ANIM_ID_PADDING, "0")}${ANIM_FILE_EXTENSION}`;
}

export function isExternalSequence(sequence: M2Sequence): boolean {
  // Client loads external .anim files when none of bits 0x20, 0x10, 0x100 are set.
  // See https://wowdev.wiki/M2
  return (sequence.flags & SEQUENCE_EXTERNAL_ANIM_MASK) === 0;
}

export interface ResolvedSequence {
  index: number;
  sequence: M2Sequence;
}

export function resolveSequence(m2: ParsedM2["m2"], animId: number): ResolvedSequence | null {
  let sequenceIndex = -1;

  if (animId >= 0 && animId < m2.animationLookup.length) {
    sequenceIndex = atOrThrow(m2.animationLookup, animId);
  }

  if (sequenceIndex < 0 || sequenceIndex >= m2.sequences.length) {
    // Fallback: some retro-ported models have a broken lookup table but the
    // sequence.id field still matches the requested animation ID.
    const directIndex = m2.sequences.findIndex((seq) => seq.id === animId);
    if (directIndex >= 0) {
      console.log(
        "[resolveSequence] lookup failed for animId=",
        animId,
        "using direct sequence.id match index=",
        directIndex,
      );
      sequenceIndex = directIndex;
    } else {
      return null;
    }
  }

  let resolvedIndex = sequenceIndex;
  let sequence = atOrThrow(m2.sequences, resolvedIndex);
  const visited = new Set<number>();
  visited.add(resolvedIndex);
  while (
    (sequence.flags & SEQUENCE_ALIAS_FLAG) !== 0 &&
    sequence.aliasNext !== ALIAS_NEXT_TERMINATOR &&
    sequence.aliasNext < m2.sequences.length &&
    !visited.has(sequence.aliasNext)
  ) {
    resolvedIndex = sequence.aliasNext;
    sequence = atOrThrow(m2.sequences, resolvedIndex);
    visited.add(resolvedIndex);
  }

  return { index: resolvedIndex, sequence };
}

export function findModernSection(
  animData: AnimFileData | null,
  sectionId: number,
): AnimSectionData | null {
  if (animData?.format !== "modern") return null;
  return animData.sections.find((section) => section.id === sectionId) ?? null;
}

export function getFirstModernSection(animData: AnimFileData | null): AnimSectionData | null {
  if (animData?.format !== "modern") return null;
  return animData.sections[0] ?? null;
}
