/** 분석 탭에서 지나온 지식 그래프의 가운데 회사들 */
export interface Trail {
  /** 이 화면의 종목. 처음에 보는 그래프의 가운데다 */
  home: string;
  seen: string[];
  /** seen 가운데 지금 보는 것 */
  at: number;
}

export const firstTrail = (home: string): Trail => ({ home, seen: [home], at: 0 });

/** 지금 가운데에 둔 회사 */
export const here = ({ seen, at }: Trail) => seen[at]!;

/** 회사를 눌러 그 회사의 그래프로 간다. 뒤로 와 있었다면 그 뒤의 것은 버린다 */
export const opened = (trail: Trail, code: string): Trail =>
  code === here(trail) ? trail : { ...trail, seen: [...trail.seen.slice(0, trail.at + 1), code], at: trail.at + 1 };

/** 앞(-1)이나 뒤(1)의 그래프로 간다. 더 갈 곳이 없으면 그대로다 */
export const moved = (trail: Trail, by: -1 | 1): Trail =>
  ({ ...trail, at: Math.min(trail.seen.length - 1, Math.max(0, trail.at + by)) });
