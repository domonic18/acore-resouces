/**
 * Coordinate conversions between the M2 file format and Three.js.
 *
 * M2 uses a right-handed coordinate system where (实测：雷龙骑手挂点 +X 前移、Z 为高度):
 *   X = forward, Y = left, Z = up
 * Three.js uses a right-handed coordinate system where:
 *   X = forward, Y = up, Z = right
 *
 * The conversion is a -90 degree rotation around X:
 *   (x, y, z) -> (x, z, -y)
 */
import { typedAt } from "./access";

export function convertM2Position(pos: ArrayLike<number>): [number, number, number] {
  return [typedAt(pos, 0), typedAt(pos, 2), -typedAt(pos, 1)];
}

export function convertM2Normal(normal: ArrayLike<number>): [number, number, number] {
  return [typedAt(normal, 0), typedAt(normal, 2), -typedAt(normal, 1)];
}
