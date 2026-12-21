import { useEffect, useMemo } from "react";
import { useThree } from "@react-three/fiber";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import type { ParsedM2 } from "@/lib/m2/types";
import { useModelBox } from "./hooks/useModelBox";
import {
  CONTACT_SHADOW_OPACITY,
  CONTACT_SHADOW_RADIUS_FACTOR,
  CONTACT_SHADOW_SIZE,
  DIRECTIONAL_LIGHTS,
  DIRECTIONAL_LIGHT_DISTANCE_FACTOR,
  HEMISPHERE_GROUND_COLOR,
  HEMISPHERE_INTENSITY,
  HEMISPHERE_SKY_COLOR,
} from "./constants";

/** 用程序化房间场景生成 IBL 环境贴图（不下载任何外部 HDR 资源）。 */
export function SceneEnvironment() {
  const gl = useThree((state) => state.gl);
  const scene = useThree((state) => state.scene);

  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    const environmentScene = new RoomEnvironment();
    const target = pmrem.fromScene(environmentScene, 0.04);
    environmentScene.dispose();
    pmrem.dispose();
    const previous = scene.environment;
    scene.environment = target.texture;
    return () => {
      scene.environment = previous;
      target.dispose();
    };
  }, [gl, scene]);

  return null;
}

interface DirectionalRigProps {
  color: number;
  intensity: number;
  position: [number, number, number];
  target: [number, number, number];
}

function DirectionalRig({ color, intensity, position, target }: DirectionalRigProps) {
  const targetObject = useMemo(() => new THREE.Object3D(), []);
  return (
    <>
      <directionalLight
        color={color}
        intensity={intensity}
        position={position}
        target={targetObject}
      />
      <primitive object={targetObject} position={target} />
    </>
  );
}

export function SceneLighting({ parsed }: { parsed: ParsedM2 }) {
  const { center, radius } = useModelBox(parsed);
  return (
    <>
      <hemisphereLight
        args={[HEMISPHERE_SKY_COLOR, HEMISPHERE_GROUND_COLOR, HEMISPHERE_INTENSITY]}
      />
      {DIRECTIONAL_LIGHTS.map((light) => {
        const direction = new THREE.Vector3(...light.offset).normalize();
        const position: [number, number, number] = [
          center.x + direction.x * radius * DIRECTIONAL_LIGHT_DISTANCE_FACTOR,
          center.y + direction.y * radius * DIRECTIONAL_LIGHT_DISTANCE_FACTOR,
          center.z + direction.z * radius * DIRECTIONAL_LIGHT_DISTANCE_FACTOR,
        ];
        return (
          <DirectionalRig
            key={light.offset.join(",")}
            color={light.color}
            intensity={light.intensity}
            position={position}
            target={[center.x, center.y, center.z]}
          />
        );
      })}
    </>
  );
}

function createContactShadowTexture(): THREE.CanvasTexture | null {
  const canvas = document.createElement("canvas");
  canvas.width = CONTACT_SHADOW_SIZE;
  canvas.height = CONTACT_SHADOW_SIZE;
  const context = canvas.getContext("2d");
  if (!context) return null;
  const half = CONTACT_SHADOW_SIZE / 2;
  const gradient = context.createRadialGradient(half, half, 0, half, half, half);
  gradient.addColorStop(0, "rgba(0, 0, 0, 0.7)");
  gradient.addColorStop(0.55, "rgba(0, 0, 0, 0.3)");
  gradient.addColorStop(1, "rgba(0, 0, 0, 0)");
  context.fillStyle = gradient;
  context.fillRect(0, 0, CONTACT_SHADOW_SIZE, CONTACT_SHADOW_SIZE);
  return new THREE.CanvasTexture(canvas);
}

/** 模型脚下的接触阴影贴片，给模型一个落地感。 */
export function ContactShadow({ parsed }: { parsed: ParsedM2 }) {
  const { box, center, radius } = useModelBox(parsed);
  const texture = useMemo(() => createContactShadowTexture(), []);

  useEffect(() => () => texture?.dispose(), [texture]);
  if (!texture) return null;

  const size = radius * CONTACT_SHADOW_RADIUS_FACTOR;
  return (
    <mesh
      rotation={[-Math.PI / 2, 0, 0]}
      position={[center.x, box.min.y + radius * 0.002, center.z]}
      renderOrder={-1}
    >
      <planeGeometry args={[size, size]} />
      <meshBasicMaterial
        map={texture}
        color={0x000000}
        transparent
        opacity={CONTACT_SHADOW_OPACITY}
        depthWrite={false}
      />
    </mesh>
  );
}
