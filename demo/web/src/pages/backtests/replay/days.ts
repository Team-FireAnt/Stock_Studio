import type { DailyRow, Epoch } from '../../../api/types';
import { kstEpoch } from '../../../format';

/** 어느 하루에 종목이 전날 종가보다 몇 % 움직였는지. 시세가 없는 날은 null 이다 */
export interface DayMove {
  day: string;
  /** 종가 */
  change: number | null;
  /** 장중에 가장 높았을 때와 낮았을 때 */
  high: number | null;
  low: number | null;
}

/** 저장된 날마다의 움직임. days 의 순서를 따른다. */
export function movesOf(days: readonly string[], daily: readonly DailyRow[]): DayMove[] {
  const rows = new Map(daily.map((r) => [r.day, r]));
  return days.map((day) => {
    const row = rows.get(day);
    if (!row || row.change_pct === null) return { day, change: null, high: null, low: null };
    const before = row.close / (1 + row.change_pct / 100);
    const from = (price: number) => (price / before - 1) * 100;
    return { day, change: row.change_pct, high: from(row.high), low: from(row.low) };
  });
}

/** 하루가 다 저장된 마지막 날. 오늘은 장이 끝나야 온전한 하루가 된다. */
export const lastWholeDay = (days: readonly string[], now: Epoch): string | undefined =>
  days.findLast((d) => kstEpoch(d, '15:30') <= now) ?? days.at(-1);
