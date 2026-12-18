import * as THREE from "three";
import type { AnimFileData, ParsedM2 } from "../types";
import {
  ANIM_FILE_HEADER_SIZE,
  ANIM_FILE_MAGIC,
  MILLISECONDS_PER_SECOND,
  QUATERNION_VALUE_SIZE_BYTES,
  VECTOR_VALUE_SIZE_BYTES,
} from "../constants";
import { atOrThrow, typedAt } from "../access";
import { convertM2Position } from "../coordinates";
import {
  findModernSection,
  getFirstModernSection,
  isExternalSequence,
  resolveSequence,
} from "./lookup";
import { hasMagicAt, parseAnimFile } from "./animFile";
import { readM2SequenceTrackData } from "./tracks";
import { buildRotationTrack, buildScaleTrack, buildTranslationTrack } from "./keys";

// ---------------------------------------------------------------------------
// Animation clip construction
// ---------------------------------------------------------------------------

export function buildAnimationClip(
  parsed: ParsedM2,
  m2Buffer: ArrayBuffer,
  animId: number,
  animBuffer: ArrayBuffer | null,
): THREE.AnimationClip | null {
  const { m2 } = parsed;

  const resolved = resolveSequence(m2, animId);
  if (!resolved) {
    console.log(
      "[buildAnimationClip] no sequence found for animId=",
      animId,
      "lookupLength=",
      m2.animationLookup.length,
      "sequences=",
      m2.sequences.length,
    );
    return null;
  }

  const { index: resolvedIndex, sequence } = resolved;
  const external = isExternalSequence(sequence);

  console.log(
    "[buildAnimationClip] animId=",
    animId,
    "resolvedIndex=",
    resolvedIndex,
    "sequence.id=",
    sequence.id,
    "aliasNext=",
    sequence.aliasNext,
    "external=",
    external,
    "flags=",
    sequence.flags,
    "length=",
    sequence.length,
  );

  if (external && !animBuffer) {
    console.log("[buildAnimationClip] external but no animBuffer");
    return null;
  }

  let animData: AnimFileData | null = null;
  if (animBuffer) {
    try {
      animData = parseAnimFile(animBuffer);

      console.log(
        "[buildAnimationClip] parsed anim file, format=",
        animData.format,
        animData.format === "modern"
          ? `sections=${animData.sections.length}`
          : `size=${animData.buffer.byteLength}`,
      );
    } catch {
      console.log("[buildAnimationClip] failed to parse anim file");
      return null;
    }
  }

  // Classic (pre-Legion) .anim files are raw M2 track data. The M2 file's
  // track offsets point into this blob. For AFM2-wrapped files the chunk
  // header is 8 bytes, so the track offsets are relative to byte 8.
  const legacyAnimBaseOffset =
    animBuffer && animData?.format === "legacy" && hasMagicAt(animBuffer, 0, ANIM_FILE_MAGIC)
      ? ANIM_FILE_HEADER_SIZE
      : 0;

  const useModernAnim = external && animData?.format === "modern";
  const modernSection = useModernAnim ? findModernSection(animData, sequence.id) : null;
  const fallbackSection = useModernAnim ? getFirstModernSection(animData) : null;
  const activeSection = modernSection ?? fallbackSection;

  const tracks: THREE.KeyframeTrack[] = [];
  const duration = sequence.length / MILLISECONDS_PER_SECOND;

  let animatedBoneCount = 0;

  // Build a bone lookup map for modern sections. Sections store bone data in a
  // parallel array, but each entry also carries the global bone ID so we can
  // verify the mapping.
  const modernBoneMap = activeSection
    ? new Map(
        activeSection.boneAnimations.map((anim, index) => [
          anim.boneId >= 0 ? anim.boneId : index,
          anim,
        ]),
      )
    : null;

  // Diagnostic summary for the root bone to help identify why full-body
  // animation is not applied.
  const rootBone = m2.bones[0];
  if (rootBone) {
    console.log(
      "[buildAnimationClip] root bone track metadata:",
      "translation",
      rootBone.translation.timestampsCount,
      rootBone.translation.valuesCount,
      "rotation",
      rootBone.rotation.timestampsCount,
      rootBone.rotation.valuesCount,
      "scale",
      rootBone.scaling.timestampsCount,
      rootBone.scaling.valuesCount,
    );
  }

  for (let boneIndex = 0; boneIndex < m2.bones.length; boneIndex++) {
    const bone = atOrThrow(m2.bones, boneIndex);
    const boneName = `bone_${boneIndex}`;

    const rawPivot = bone.pivotPoint;
    const parentPivot: ArrayLike<number> =
      bone.parentID >= 0 && bone.parentID < m2.bones.length
        ? atOrThrow(m2.bones, bone.parentID).pivotPoint
        : [0, 0, 0];
    const basePosition = convertM2Position([
      typedAt(rawPivot, 0) - typedAt(parentPivot, 0),
      typedAt(rawPivot, 1) - typedAt(parentPivot, 1),
      typedAt(rawPivot, 2) - typedAt(parentPivot, 2),
    ]);

    let translationData: ReturnType<typeof readM2SequenceTrackData> | null = null;
    let rotationData: ReturnType<typeof readM2SequenceTrackData> | null = null;
    let scalingData: ReturnType<typeof readM2SequenceTrackData> | null = null;

    if (activeSection) {
      const boneAnim = modernBoneMap?.get(boneIndex);
      if (boneAnim) {
        translationData = boneAnim.translation;
        rotationData = boneAnim.rotation;
        scalingData = boneAnim.scaling;
      }
    } else {
      const useExternalAnimBuffer = external && animData?.format === "legacy" && animBuffer;
      const outerBuffer = m2Buffer;
      const dataBuffer = useExternalAnimBuffer ? animBuffer : m2Buffer;
      const dataBaseOffset = useExternalAnimBuffer ? legacyAnimBaseOffset : 0;
      translationData = readM2SequenceTrackData(
        outerBuffer,
        dataBuffer,
        0,
        dataBaseOffset,
        bone.translation,
        resolvedIndex,
        VECTOR_VALUE_SIZE_BYTES,
      );
      rotationData = readM2SequenceTrackData(
        outerBuffer,
        dataBuffer,
        0,
        dataBaseOffset,
        bone.rotation,
        resolvedIndex,
        QUATERNION_VALUE_SIZE_BYTES,
      );
      scalingData = readM2SequenceTrackData(
        outerBuffer,
        dataBuffer,
        0,
        dataBaseOffset,
        bone.scaling,
        resolvedIndex,
        VECTOR_VALUE_SIZE_BYTES,
      );
    }

    if (
      translationData &&
      translationData.timestamps.length > 0 &&
      translationData.values.length > 0
    ) {
      const track = buildTranslationTrack(boneName, translationData, basePosition);
      if (track) {
        tracks.push(track);
        animatedBoneCount++;
      }
    }

    if (rotationData && rotationData.timestamps.length > 0 && rotationData.values.length > 0) {
      const track = buildRotationTrack(boneName, rotationData);
      if (track) {
        tracks.push(track);
        animatedBoneCount++;
      }
    }

    if (boneIndex === 0) {
      console.log(
        "[buildAnimationClip] root bone resolved track counts:",
        "translation",
        translationData?.timestamps.length ?? 0,
        translationData?.values.length ?? 0,
        "rotation",
        rotationData?.timestamps.length ?? 0,
        rotationData?.values.length ?? 0,
        "scale",
        scalingData?.timestamps.length ?? 0,
        scalingData?.values.length ?? 0,
      );
    }

    if (scalingData && scalingData.timestamps.length > 0 && scalingData.values.length > 0) {
      const track = buildScaleTrack(boneName, scalingData);
      if (track) {
        tracks.push(track);
        animatedBoneCount++;
      }
    }
  }

  console.log(
    "[buildAnimationClip] generated",
    tracks.length,
    "tracks for",
    animatedBoneCount,
    "bone tracks",
    "total bones=",
    m2.bones.length,
  );
  if (tracks.length === 0) {
    return null;
  }

  return new THREE.AnimationClip(`anim_${animId}`, duration, tracks);
}
