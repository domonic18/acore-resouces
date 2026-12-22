import * as THREE from "three";
import { typedAt } from "./access";
import type { ParsedM2 } from "./types";
import { convertM2Position } from "./coordinates";

export const DEFAULT_CAMERA_FOV = 45;
export const CAMERA_FIT_MARGIN = 1.15;
/** 默认观察方向（Three 空间）：模型前上方偏右侧的 3/4 视角。 */
export const DEFAULT_VIEW_DIRECTION = new THREE.Vector3(0.8, 0.45, 1).normalize();

export type CameraPreset = "default" | "front" | "back" | "left" | "right" | "top" | "bottom";

/** 定向预设按 M2 坐标定义（+X 前、+Y 左、+Z 上），渲染前转换到 Three 空间。 */
const PRESET_DIRECTIONS_M2: Record<Exclude<CameraPreset, "default">, [number, number, number]> = {
  front: [1, 0, 0],
  back: [-1, 0, 0],
  left: [0, 1, 0],
  right: [0, -1, 0],
  top: [0, 0, 1],
  bottom: [0, 0, -1],
};

export interface ModelBox {
  box: THREE.Box3;
  center: THREE.Vector3;
  radius: number;
}

/** 按实际顶点位置（绑定姿态）求模型包围盒，比 submesh 包围球并集紧凑得多。 */
export function computeModelBox(parsed: ParsedM2): ModelBox {
  const { m2, skin } = parsed;
  const box = new THREE.Box3();
  const point = new THREE.Vector3();

  for (const submesh of skin.submeshes) {
    const end = submesh.startTriangle + submesh.triangleCount;
    for (let i = submesh.startTriangle; i < end; i++) {
      const vertex = m2.vertices[typedAt(skin.indices, typedAt(skin.triangles, i))];
      if (!vertex) continue;
      const [x, y, z] = convertM2Position(vertex.position);
      if (Number.isNaN(x) || Number.isNaN(y) || Number.isNaN(z)) continue;
      box.expandByPoint(point.set(x, y, z));
    }
  }

  if (box.isEmpty()) {
    box.setFromCenterAndSize(new THREE.Vector3(), new THREE.Vector3(1, 1, 1));
  }
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  return { box, center: sphere.center.clone(), radius: Math.max(sphere.radius, 0.01) };
}

/** 相机屏幕基向量；观察方向与世界上轴平行（顶/底预设）时改用 +Z 做参考，避免叉积归零。 */
function cameraBasis(viewDirection: THREE.Vector3): { right: THREE.Vector3; up: THREE.Vector3 } {
  const referenceUp =
    Math.abs(viewDirection.y) > 0.999 ? new THREE.Vector3(0, 0, 1) : new THREE.Vector3(0, 1, 0);
  const right = new THREE.Vector3().crossVectors(referenceUp, viewDirection).normalize();
  const up = new THREE.Vector3().crossVectors(viewDirection, right).normalize();
  return { right, up };
}

/** 让包围盒八个角都落进视锥的最小相机距离（按观察方向逐角投影）。 */
export function fitCameraDistance(
  box: THREE.Box3,
  fovDegrees: number,
  aspect: number,
  viewDirection: THREE.Vector3,
  margin: number = CAMERA_FIT_MARGIN,
): number {
  const center = box.getCenter(new THREE.Vector3());
  const tanVertical = Math.tan(THREE.MathUtils.degToRad(fovDegrees) / 2);
  const tanHorizontal = tanVertical * aspect;
  const { right, up } = cameraBasis(viewDirection);
  const corner = new THREE.Vector3();
  const relative = new THREE.Vector3();
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  let distance = 0;
  for (const x of [box.min.x, box.max.x]) {
    for (const y of [box.min.y, box.max.y]) {
      for (const z of [box.min.z, box.max.z]) {
        corner.set(x, y, z);
        relative.subVectors(corner, center);
        const depthOffset = relative.dot(viewDirection);
        distance = Math.max(
          distance,
          Math.abs(relative.dot(right)) / tanHorizontal + depthOffset,
          Math.abs(relative.dot(up)) / tanVertical + depthOffset,
        );
      }
    }
  }
  return Math.max(distance * margin, sphere.radius * 0.5);
}

export interface CameraFit {
  position: THREE.Vector3;
  target: THREE.Vector3;
  near: number;
  far: number;
}

/** 把相机放到能完整框住模型的位置，并按模型尺度收紧近远裁剪面。 */
export function frameModel(
  model: ModelBox,
  camera: { fov: number; aspect: number },
  viewDirection: THREE.Vector3,
  margin?: number,
): CameraFit {
  const distance = fitCameraDistance(model.box, camera.fov, camera.aspect, viewDirection, margin);
  return {
    position: model.center.clone().addScaledVector(viewDirection, distance),
    target: model.center.clone(),
    near: Math.max(model.radius / 100, 0.001),
    far: Math.max(model.radius * 100, 10),
  };
}

/** 预设视角的观察方向（Three 空间）：M2 方向经与 convertM2Position 相同的旋转得到。 */
export function presetViewDirection(preset: CameraPreset): THREE.Vector3 {
  if (preset === "default") return DEFAULT_VIEW_DIRECTION.clone();
  const [x, y, z] = PRESET_DIRECTIONS_M2[preset];
  return new THREE.Vector3(x, z, -y).normalize();
}
