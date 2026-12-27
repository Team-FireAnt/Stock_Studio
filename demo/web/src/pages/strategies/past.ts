import type { Run, RunRow } from '../../api/types';

/** 골라 볼 실행 하나 */
export type Past = Pick<RunRow, 'id' | 'started'> & Partial<Pick<RunRow, 'pnl'>>;

/** 골라 볼 수 있는 실행. 늦게 켠 것이 먼저다. 지금 보는 것은 목록에 아직 없거나 너무 오래되어 빠졌어도 넣는다 */
export function pastOf(rows: readonly RunRow[], shown: Pick<Run, 'id' | 'started'>): Past[] {
  const all: Past[] = rows.some((r) => r.id === shown.id) ? [...rows] : [...rows, shown];
  return all.sort((a, b) => b.id - a.id);
}
