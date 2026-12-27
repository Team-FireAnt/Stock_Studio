import { describe, expect, it } from 'vitest';
import type { DailyRow } from '../../../api/types';
import { kstEpoch } from '../../../format';
import { lastWholeDay, movesOf } from './days';

const row = (day: string, close: number, change_pct: number | null, high = close, low = close) =>
  ({ day, close, change_pct, high, low }) as DailyRow;

describe('날마다의 움직임', () => {
  it('종가, 최고가, 최저가를 모두 전날 종가와 견준다', () => {
    const [move] = movesOf(['2026-12-23'], [row('2026-12-23', 110, 10, 120, 95)]);
    expect(move).toEqual({ day: '2026-12-23', change: 10, high: expect.closeTo(20), low: expect.closeTo(-5) });
  });

  it('저장된 날의 순서를 따르고, 시세가 없거나 견줄 전날이 없는 날은 비워 둔다', () => {
    const daily = [row('2026-12-23', 110, 10), row('2026-12-22', 100, null)]; // 서버는 최신 날부터 준다
    const moves = movesOf(['2026-12-21', '2026-12-22', '2026-12-23'], daily);
    expect(moves.map((m) => m.day)).toEqual(['2026-12-21', '2026-12-22', '2026-12-23']);
    expect(moves.map((m) => m.change)).toEqual([null, null, 10]);
    expect(moves[1]).toMatchObject({ high: null, low: null });
  });
});

describe('처음에 골라 둘 날', () => {
  const days = ['2026-12-22', '2026-12-23', '2026-12-24'];
  it('장이 끝나기 전의 오늘은 건너뛴다', () => {
    expect(lastWholeDay(days, kstEpoch('2026-12-24', '15:29'))).toBe('2026-12-23');
    expect(lastWholeDay(days, kstEpoch('2026-12-24', '15:30'))).toBe('2026-12-24');
  });
  it('오늘 하루만 저장돼 있으면 오늘을, 아무것도 없으면 아무 날도 고르지 않는다', () => {
    expect(lastWholeDay(['2026-12-24'], kstEpoch('2026-12-24', '10:00'))).toBe('2026-12-24');
    expect(lastWholeDay([], 0)).toBeUndefined();
  });
});
