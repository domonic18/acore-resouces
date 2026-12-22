import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { BatchMaterialDescriptor } from "@/lib/m2/material";
import { createBatchMaterial } from "@/lib/m2/material";
import { useOptionalTexture } from "./hooks/useOptionalTexture";

interface M2MaterialMeshProps {
  geometry: THREE.BufferGeometry;
  descriptor: BatchMaterialDescriptor;
  textureUrl: string | null;
  renderOrder: number;
  wireframe: boolean;
  skeleton: THREE.Skeleton | null;
  rootBone: THREE.Bone | null;
}

export function M2MaterialMesh({
  geometry,
  descriptor,
  textureUrl,
  renderOrder,
  wireframe,
  skeleton,
  rootBone,
}: M2MaterialMeshProps) {
  const texture = useOptionalTexture(textureUrl);
  const meshRef = useRef<THREE.SkinnedMesh | THREE.Mesh>(null);
  const material = useMemo(() => createBatchMaterial(descriptor), [descriptor]);

  useEffect(() => {
    material.map = texture;
    material.needsUpdate = true;
  }, [material, texture]);

  useEffect(() => {
    material.wireframe = wireframe;
  }, [material, wireframe]);

  useEffect(() => () => material.dispose(), [material]);

  useEffect(() => {
    const mesh = meshRef.current;
    if (!mesh || !skeleton || !(mesh instanceof THREE.SkinnedMesh)) return;
    rootBone?.updateMatrixWorld(true);
    // 骨骼世界矩阵就位后按绑定姿态求逆矩阵，再绑定（只能在挂载时做一次，动画开始后重做会漂移）
    skeleton.calculateInverses();
    mesh.bind(skeleton);
  }, [skeleton, rootBone]);

  const commonProps = { geometry, material, renderOrder };

  if (skeleton) {
    return <skinnedMesh ref={meshRef as React.RefObject<THREE.SkinnedMesh>} {...commonProps} />;
  }
  return <mesh ref={meshRef as React.RefObject<THREE.Mesh>} {...commonProps} />;
}
