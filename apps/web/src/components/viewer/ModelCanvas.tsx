import { Canvas } from "@react-three/fiber";
import { OrbitControls, Grid } from "@react-three/drei";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type * as THREE from "three";
import { M2Scene } from "./M2Scene";
import { CameraController } from "./CameraController";
import { ContactShadow, SceneEnvironment, SceneLighting } from "./SceneLighting";
import { useModelBox } from "./hooks/useModelBox";
import { AUTO_ROTATE_SPEED, GRID_FADE_DISTANCE, TONE_MAPPING_EXPOSURE } from "./constants";
import type { ParsedM2 } from "@/lib/m2/types";
import type { CameraPreset } from "./types";

interface ModelCanvasProps {
  initialCamera: { position: THREE.Vector3; fov: number };
  parsed: ParsedM2;
  textureUrls: Record<number, string>;
  scale?: number;
  wireframe: boolean;
  animationClip: THREE.AnimationClip | null;
  isPlaying: boolean;
  playbackRate: number;
  controlsRef: React.RefObject<OrbitControlsImpl>;
  autoRotate: boolean;
  cameraPreset: CameraPreset | null;
  frameNonce: number;
}

export function ModelCanvas({
  initialCamera,
  parsed,
  textureUrls,
  scale = 1,
  wireframe,
  animationClip,
  isPlaying,
  playbackRate,
  controlsRef,
  autoRotate,
  cameraPreset,
  frameNonce,
}: ModelCanvasProps) {
  return (
    // 不设 flat / linear：R3F 默认 ACESFilmic 色调映射 + sRGB 输出，与光照参数配套
    <Canvas
      camera={initialCamera}
      gl={{ antialias: true, alpha: true }}
      onCreated={({ gl }) => {
        gl.toneMappingExposure = TONE_MAPPING_EXPOSURE;
      }}
    >
      <SceneEnvironment />
      <SceneLighting parsed={parsed} />
      <ContactShadow parsed={parsed} />
      <GroundGrid parsed={parsed} />
      <M2Scene
        parsed={parsed}
        textureUrls={textureUrls}
        scale={scale}
        wireframe={wireframe}
        animationClip={animationClip}
        isPlaying={isPlaying}
        playbackRate={playbackRate}
      />
      <CameraController parsed={parsed} preset={cameraPreset} frameNonce={frameNonce} />
      <OrbitControls
        ref={controlsRef}
        autoRotate={autoRotate}
        autoRotateSpeed={AUTO_ROTATE_SPEED}
      />
    </Canvas>
  );
}

function GroundGrid({ parsed }: { parsed: ParsedM2 }) {
  const { box } = useModelBox(parsed);
  return <Grid infiniteGrid fadeDistance={GRID_FADE_DISTANCE} position={[0, box.min.y, 0]} />;
}
