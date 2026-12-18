/**
 * 索引访问收口。开启 noUncheckedIndexedAccess 后，下标读一律是 `T | undefined`：
 * - 普通数组在调用方已做边界检查时用 `atOrThrow`，越界即数据损坏，显式失败而不是静默 undefined；
 * - TypedArray 用 `typedAt` 回落 NaN，让既有的 `Number.isFinite` 守卫自然过滤掉坏值。
 */
export function atOrThrow<T>(items: readonly T[], index: number): T {
  const item = items[index];
  if (item === undefined) {
    throw new RangeError(`index ${index} out of range (${items.length} items)`);
  }
  return item;
}

export function typedAt(items: ArrayLike<number>, index: number): number {
  return items[index] ?? Number.NaN;
}
