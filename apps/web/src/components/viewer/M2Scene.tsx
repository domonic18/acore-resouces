import { useEffect, useMemo } from "react";
import type * as THREE from "three";
import type { ParsedM2 } from "@/lib/m2/types";
import { buildSubmeshGeometry, type SubmeshGeometry } from "@/lib/m2/geometry";
import { buildSkeleton } from "@/lib/m2/skeleton";
import { describeBatchMaterial, resolveTextureUrl } from "@/lib/m2/material";
import { M2MaterialMesh } from "./M2MaterialMesh";
import { useM2AnimationMixer } from "./hooks/useM2AnimationMixer";
import { MODEL_ROOT_ROTATION_X } from "./constants";

interface M2SceneProps {
  parsed: ParsedM2;
  textureUrls: Record<number, string>;
  scale?: number;
  wireframe?: boolean;
  animationClip?: THREE.AnimationClip | null;
  isPlaying?: boolean;
  playbackRate?: number;
}

interface BatchMeshSpec {
  key: string;
  submeshIndex: number;
  textureUrl: string | null;
  descriptor: ReturnType<typeof describeBatchMaterial>;
  renderOrder: number;
}

export function M2Scene({
  parsed,
  textureUrls,
  scale = 1,
  wireframe = false,
  animationClip = null,
  isPlaying = true,
  playbackRate = 1,
}: M2SceneProps) {
  const { m2, skin } = parsed;

  const submeshGeometries = useMemo(() => {
    const geometries = new Map<number, SubmeshGeometry>();
    for (let i = 0; i < skin.submeshes.length; i++) {
      try {
        const built = buildSubmeshGeometry(m2, skin, i);
        if (built && built.geometry.attributes.position?.count) {
          geometries.set(i, built);
        }
      } catch (err) {
        console.warn(`Submesh ${i} geometry build failed:`, err);
      }
    }
    return geometries;
  }, [m2, skin]);

  // 每个 batch 一张网格：同一 submesh 可叠多层不同混合模式的贴图，按 layer 决定绘制顺序
  const batchSpecs = useMemo(() => {
    const specs: BatchMeshSpec[] = [];
    const covered = new Set<number>();
    for (const [batchIndex, batch] of skin.batches.entries()) {
      if (!submeshGeometries.has(batch.submeshIndex)) continue;
      covered.add(batch.submeshIndex);
      specs.push({
        key: `batch-${batchIndex}-${batch.submeshIndex}`,
        submeshIndex: batch.submeshIndex,
        textureUrl: resolveTextureUrl(m2, batch, textureUrls),
        descriptor: describeBatchMaterial(m2.materials[batch.materialIndex], batch.layer),
        renderOrder: batch.layer,
      });
    }
    // 没有 batch 引用的 submesh 用无贴图默认材质兜底，保证模型完整
    for (const submeshIndex of submeshGeometries.keys()) {
      if (covered.has(submeshIndex)) continue;
      specs.push({
        key: `submesh-${submeshIndex}`,
        submeshIndex,
        textureUrl: null,
        descriptor: describeBatchMaterial(undefined, 0),
        renderOrder: 0,
      });
    }
    return specs;
  }, [m2, skin, submeshGeometries, textureUrls]);

  const skeletonResult = useMemo(() => buildSkeleton(m2.bones), [m2.bones]);
  const skeleton = skeletonResult?.skeleton ?? null;
  const rootBone = skeletonResult?.rootBone ?? null;

  useM2AnimationMixer(rootBone, skeleton, animationClip, isPlaying, playbackRate);

  useEffect(() => {
    return () => {
      submeshGeometries.forEach((item) => item.geometry.dispose());
    };
  }, [submeshGeometries]);

  return (
    <group rotation={[MODEL_ROOT_ROTATION_X, 0, 0]} scale={[scale, scale, scale]}>
      {rootBone && <primitive object={rootBone} />}
      {batchSpecs.map((spec) => {
        const item = submeshGeometries.get(spec.submeshIndex);
        if (!item) return null;
        return (
          <M2MaterialMesh
            key={spec.key}
            geometry={item.geometry}
            descriptor={spec.descriptor}
            textureUrl={spec.textureUrl}
            renderOrder={spec.renderOrder}
            wireframe={wireframe}
            skeleton={item.hasSkinning ? skeleton : null}
            rootBone={item.hasSkinning ? rootBone : null}
          />
        );
      })}
    </group>
  );
}
