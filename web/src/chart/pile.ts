/** 두 점의 지름이 이만큼 넘게 겹치면 겹친 것으로 본다 */
export const OVERLAP = 0.7;

/**
 * 화면에서 겹친 점끼리 묶는다. 가로와 세로를 함께 보므로 같은 때의 점이라도 놓인 자리가 다르면 묶지 않는다.
 * size 는 점의 지름(px)이고, 묶음마다 넣은 순서가 그대로다.
 */
export function pilesOf<T extends { x: number; y: number }>(items: readonly T[], size: number): T[][] {
  const reach = size * (1 - OVERLAP);
  const piles: T[][] = [];
  for (const item of items) {
    const pile = piles.find(([first]) => Math.hypot(first!.x - item.x, first!.y - item.y) <= reach);
    if (pile) pile.push(item);
    else piles.push([item]);
  }
  return piles;
}
