export type OrbitPlace = readonly [
  u: number,
  v: number,
  scale: number,
  roll: number,
  yaw: number,
  pitch: number,
];

// 空间坐标为画幅比例，近景的卡面更亮、视差更大。最后三列为滚转、偏航、俯仰角。
export const ORBIT_PLACES: readonly OrbitPlace[] = [
  [0.439, 0.398, 1.14, -13, 17, -9],
  [0.247, 0.459, 0.85, 14, -24, 9],
  [0.769, 0.247, 0.79, 14, -21, 7],
  [0.578, 0.591, 0.71, 10, 26, -8],
  [0.102, 0.275, 0.45, -24, 27, -21],
  [0.56, 0.164, 0.53, 14, -33, 13],
  [0.863, 0.583, 0.81, -16, 31, -10],
  [0.661, 0.395, 0.91, 13, 19, 8],
  [0.301, 0.199, 0.55, 9, 31, -13],
  [0.367, 0.642, 0.51, 20, -28, 14],
  [0.923, 0.322, 0.4, 30, 28, -16],
  [0.135, 0.649, 0.66, -22, -31, 12],
  [0.737, 0.674, 0.38, 24, -30, -7],
  [0.072, 0.473, 0.31, 28, 39, 18],
  [0.531, 0.365, 0.3, -21, 31, -5],
  [0.256, 0.722, 0.34, 9, -30, 17],
];

const PLACES_BY_SCALE_DESC: readonly OrbitPlace[] = [...ORBIT_PLACES].sort(
  (a, b) => b[2] - a[2],
);

/**
 * 按 places 里的缩放值从大到小取前 N 个位置（最多 16 个），保证最近景先排满。
 */
export function pickPlacesForCount(count: number): readonly OrbitPlace[] {
  const clamped = Math.max(0, Math.min(count, ORBIT_PLACES.length));
  return PLACES_BY_SCALE_DESC.slice(0, clamped);
}
