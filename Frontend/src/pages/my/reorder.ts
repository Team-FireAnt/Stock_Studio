/** 끌던 것을 `to` 자리에 놓는다. */
export function moveTo<T>(items: T[], from: number, to: number): T[] {
  const target = Math.min(items.length - 1, Math.max(0, to));
  if (from === target || from < 0 || from >= items.length) return items;
  const next = [...items];
  next.splice(target, 0, ...next.splice(from, 1));
  return next;
}

/** 줄들의 가운데 높이를 보고 포인터가 몇 번째 자리에 있는지. */
export const placeAt = (y: number, middles: number[]): number => middles.filter((middle) => middle < y).length;
