import { useEffect } from "react";
import { useThree } from "@react-three/fiber";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { frameModel, presetViewDirection } from "@/lib/m2/camera";
import type { CameraPreset } from "./types";
import type { ParsedM2 } from "@/lib/m2/types";
import { useModelBox } from "./hooks/useModelBox";

interface CameraControllerProps {
  parsed: ParsedM2;
  preset: CameraPreset | null;
  /** 重置视角计数器：预设未变（已是 default）时也要能重新取景。 */
  frameNonce: number;
}

export function CameraController({ parsed, preset, frameNonce }: CameraControllerProps) {
  const { camera, controls: rawControls } = useThree();
  const controls = rawControls as OrbitControlsImpl | null;
  const model = useModelBox(parsed);

  useEffect(() => {
    if (!(camera instanceof THREE.PerspectiveCamera)) return;
    const fit = frameModel(model, camera, presetViewDirection(preset ?? "default"));
    camera.position.copy(fit.position);
    camera.near = fit.near;
    camera.far = fit.far;
    camera.updateProjectionMatrix();
    if (controls) {
      controls.target.copy(fit.target);
      controls.update();
    } else {
      camera.lookAt(fit.target);
    }
  }, [camera, controls, model, preset, frameNonce]);

  return null;
}
